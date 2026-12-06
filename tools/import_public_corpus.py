"""Pinned public data importer. Source code is data: never execute imported programs."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import urllib.request
from fractions import Fraction
from llm_benchmark import normalized
from train_large_llm import read_dataset

SOURCES={
    "gsm8k":{"repo":"openai/gsm8k","revision":"740312add88f781978c0658806c59bc2815b9866","config":"main","license":"MIT","splits":{"train":7473,"test":1319}},
    "mbpp":{"repo":"google-research-datasets/mbpp","revision":"4bb6404fdc6cacfda99d4ac4205087b89d32030c","config":"sanitized","license":"CC-BY-4.0","splits":{"train":120,"validation":43,"test":257}},
}
GSM_PREFIX="Solve this math problem. Show the calculation, then finish with #### followed by the final number.\n"
CODE_PREFIX="Write a Python solution to the following task. Return Python code only.\n"
LIMIT=16*1024*1024
NUMBER=re.compile(r"-?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:/[1-9][0-9]*)?")
def compact(x):return json.dumps(x,ensure_ascii=False,separators=(",",":"),allow_nan=False)
def sha(b):return hashlib.sha256(b).hexdigest()

def final_number(text):
    if not isinstance(text,str) or len(text)>12000:return None
    match=re.search(r"(?:^|\n)####[ \t]*([^\r\n]+)\s*\Z",text)
    if not match:return None
    value=match.group(1).strip().replace(",","")
    if len(value)>64 or not NUMBER.fullmatch(value):return None
    try:return str(Fraction(value))
    except (ValueError,ZeroDivisionError):return None

def fetch(url,limit=LIMIT):
    request=urllib.request.Request(url,headers={"User-Agent":"NEXUS-public-corpus/1"})
    with urllib.request.urlopen(request,timeout=90) as response:
        if not response.geturl().startswith("https://"):raise ValueError("insecure download")
        data=response.read(limit+1)
    if len(data)>limit or not data:raise ValueError("download size")
    return data

def source_url(name,path):
    s=SOURCES[name]
    return f"https://huggingface.co/datasets/{s['repo']}/resolve/{s['revision']}/{path}"

def load_sources():
    import pyarrow as pa
    import pyarrow.parquet as pq
    records={};raw_manifest={}
    for name,s in SOURCES.items():
        records[name]={};raw_manifest[name]={}
        for split,count in s["splits"].items():
            url=source_url(name,f"{s['config']}/{split}-00000-of-00001.parquet")
            raw=fetch(url)
            table=pq.read_table(pa.BufferReader(raw))
            if table.num_rows!=count:raise ValueError("upstream row count mismatch")
            records[name][split]=table.to_pylist()
            raw_manifest[name][split]={"url":url,"sha256":sha(raw),"bytes":len(raw),"rows":count}
    return records,raw_manifest

def clean(name,split,index,row):
    if name=="gsm8k":
        question=row["question"];answer=row["answer"]
        final=final_number(answer)
        if final is None:raise ValueError("invalid GSM final number")
        # Remove source calculator annotations, retain authored explanation.
        answer=re.sub(r"<<[^<>\r\n]*>>","",answer)
        target={"final_number":final}
        prefix=GSM_PREFIX
    else:
        question=row["prompt"];answer=row["code"]
        if type(row["task_id"]) is not int:raise ValueError("invalid MBPP ID")
        target={"task_id":row["task_id"]}
        prefix=CODE_PREFIX
    if any(not isinstance(v,str) or not v.strip() or len(v)>12000 for v in (question,answer)) or len(prefix+question)>12000:raise ValueError("invalid public sample")
    return {"question":prefix+question,"answer":answer}, {"source":name,"source_split":split,"source_index":index,"source_row_sha256":sha(compact(row).encode()),**target}

def prepare(records,excluded=()):
    # Keep official test rows out of training, even if duplicated upstream.
    seen=set(excluded);result={k:[] for k in ("train","validation","test")};meta={k:[] for k in result};dropped={}
    for split in ("test","validation","train"):
        for name,source in records.items():
            for index,row in enumerate(source.get(split,[])):
                example,info=clean(name,split,index,row)
                key=normalized(example["question"])
                rawkey=normalized(row["question"] if name=="gsm8k" else row["prompt"])
                if key in seen or rawkey in seen:
                    k=f"{name}/{split}";dropped[k]=dropped.get(k,0)+1;continue
                seen.update((key,rawkey))
                dest=split
                # Reserve ~5% of official GSM train for validation by stable hash.
                if name=="gsm8k" and split=="train" and int(sha(rawkey.encode())[:8],16)%20==0:dest="validation"
                info["example_sha256"]=sha(compact(example).encode())
                result[dest].append(example);meta[dest].append(info)
    return result,meta,dropped

def write_rows(path,rows):
    raw=("\n".join(compact(r) for r in rows)+"\n").encode("utf-8")
    path.write_bytes(raw)
    return {"samples":len(rows),"sha256":sha(raw)}

def build(synthetic,out):
    synthetic=Path(synthetic);out=Path(out)
    old={k:read_dataset(synthetic/f"{k}.jsonl") for k in ("train","validation","heldout")}
    excluded=set.union(*(x[1] for x in old.values()))
    records,raw_manifest=load_sources()
    public,meta,dropped=prepare(records,excluded)
    out.mkdir(parents=True,exist_ok=False)
    # Keep original copyright and permission notice and dataset cards alongside data.
    notice_url="https://raw.githubusercontent.com/openai/grade-school-math/3101c7d5072418e28b9008a6636bde82a006892c/LICENSE"
    notice=fetch(notice_url,65536)
    if b"MIT License" not in notice or b"OpenAI" not in notice:raise ValueError("unexpected GSM8K license")
    (out/"GSM8K-LICENSE.txt").write_bytes(notice)
    for name in SOURCES:
        (out/f"{name}-DATASET-CARD.md").write_bytes(fetch(source_url(name,"README.md"),256*1024))
    (out/"ATTRIBUTION.txt").write_text("GSM8K: OpenAI, Cobbe et al. (2021), Training Verifiers to Solve Math Word Problems. MIT; see GSM8K-LICENSE.txt. Changes: prompts wrapped, calculator annotations removed, normalized deduplication and validation split.\nMBPP: Google Research, Austin et al. (2021), Program Synthesis with Large Language Models. CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ . Changes: prompt wrapper, selection of sanitized splits, normalized deduplication. Original: https://huggingface.co/datasets/google-research-datasets/mbpp . See pinned dataset cards and manifest. Synthetic rows are repository-authored. No endorsement implied.\n",encoding="utf-8")
    counts={}
    for split in ("train","validation","test"):
        counts[split]=write_rows(out/f"public-{split}.jsonl",public[split])
        counts[split]["provenance"]=write_rows(out/f"public-{split}-provenance.jsonl",meta[split])
        counts[split]["by_source"]={name:sum(x["source"]==name for x in meta[split]) for name in SOURCES}
    combined={k:write_rows(out/f"{k}.jsonl",old[k][0]+public[k]) for k in ("train","validation")}
    combined["synthetic_heldout"]=write_rows(out/"synthetic-heldout.jsonl",old["heldout"][0])
    manifest={"format":"nexus-public-curriculum-v1","sources":SOURCES,"downloads":raw_manifest,"public":counts,"combined":combined,"duplicates_dropped":dropped,"synthetic_inputs":{k:{"samples":len(v[0]),"sha256":v[2]} for k,v in old.items()},"limitations":"Public human-authored tasks, not private unseen benchmarks. Base-model pretraining contamination and source errors possible. MBPP code not executed or functionally evaluated. No production approval.","production_eligible":False,"activated":False}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2,allow_nan=False),encoding="utf-8")
    return manifest

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--synthetic",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(build(a.synthetic,a.output),indent=2,allow_nan=False),flush=True)
