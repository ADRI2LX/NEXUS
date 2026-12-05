"""Explicit offline curation of signed knowledge for supervised learning.

A curator chooses each revision, label and rights declaration. Signatures verify
source integrity, not factual accuracy, rights, label accuracy or consent.
The output is JSONL accepted by the existing classifier training tools.
"""
import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
import learning
import policy

MAX_SELECTION=1000
FORMAT="nexus-curated-example-v1"

def read_source(binary,library,ident):
    if not isinstance(ident,str) or not policy.ID.fullmatch(ident):raise ValueError("invalid revision ID")
    result=subprocess.run([str(binary),"read-document",str(library),ident],check=True,capture_output=True,encoding="utf-8",timeout=30)
    doc=json.loads(result.stdout)
    if doc["id"]!=ident or not policy.ID.fullmatch(doc["author"]) or doc["kind"]!="text" or doc["truncated"]:raise ValueError("complete signed text required")
    text=doc["text"]
    if not isinstance(text,str) or not 0<len(text)<=learning.MAX_TEXT or not learning.tokens(text):raise ValueError("text outside training limits")
    return doc

def record(binary,library,entry,authors):
    if not isinstance(entry,dict) or set(entry)!={"revision_id","label","rights"}:raise ValueError("expected revision_id, label and rights")
    label,rights=entry["label"],entry["rights"]
    if not isinstance(label,str) or not label.strip() or len(label)>100 or label=="__abstain__":raise ValueError("invalid curator label")
    if not isinstance(rights,str) or not rights.strip() or len(rights)>500:raise ValueError("explicit rights declaration required")
    doc=read_source(binary,library,entry["revision_id"])
    if authors is not None and authors.get(doc["author"],"unknown")!="trusted":raise ValueError("author is not trusted by selected policy")
    if any(s.startswith("urn:nexus:") and s!="urn:nexus:mobile-draft-import-v1" for s in doc["sources"]):raise ValueError("ordinary text documents only")
    return {"format":FORMAT,"revision_id":doc["id"],"author_fingerprint":doc["author"],"title":doc["title"],"parents":doc["parents"],"sources":doc["sources"],"text":doc["text"],"label":label,"rights":rights,"text_sha256":hashlib.sha256(doc["text"].encode("utf-8")).hexdigest(),"label_origin":"curator_supplied","rights_verified":False}

def render(binary,library,entries,trust_policy=None):
    if not isinstance(entries,list) or not 1<=len(entries)<=MAX_SELECTION:raise ValueError("select 1–1000 revisions")
    authors=policy.load(trust_policy) if trust_policy is not None else None
    seen_ids=set();seen_text=set();data=bytearray()
    for entry in entries:
        row=record(binary,library,entry,authors)
        digest=learning.fingerprint(row["text"])
        if row["revision_id"] in seen_ids or digest in seen_text:raise ValueError("duplicate revision or normalized text")
        seen_ids.add(row["revision_id"]);seen_text.add(digest)
        encoded=(json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode("utf-8")
        if len(data)+len(encoded)>learning.MAX_DATASET_BYTES:raise ValueError("dataset exceeds limit")
        data.extend(encoded)
    return bytes(data)

def build(binary,library,selection,output,trust_policy=None):
    library=Path(library).resolve(strict=True);output=Path(output).resolve()
    if output.is_relative_to(library):raise ValueError("dataset must be outside signed library")
    entries=json.loads(learning.bounded_read(selection,1024*1024))
    data=render(binary,library,entries,trust_policy)
    with tempfile.NamedTemporaryFile(dir=output.parent,delete=False) as handle:
        tmp=Path(handle.name)
        try:
            handle.write(data);handle.flush();os.fsync(handle.fileno());handle.close()
            os.link(tmp,output)
        finally:tmp.unlink(missing_ok=True)
    return {"samples":len(entries),"sha256":hashlib.sha256(data).hexdigest(),"rights_verified":False}

def verify(binary,library,path,trust_policy=None):
    data=learning.bounded_read(path,learning.MAX_DATASET_BYTES)
    rows=[json.loads(line) for line in data.decode("utf-8").split("\n") if line]
    if len(rows)>MAX_SELECTION or any(not isinstance(r,dict) for r in rows):raise ValueError("invalid curated dataset")
    entries=[{k:r[k] for k in ("revision_id","label","rights")} for r in rows]
    expected=render(binary,library,entries,trust_policy)
    if data!=expected:raise ValueError("dataset differs from signed source or canonical metadata")
    return {"samples":len(rows),"sha256":hashlib.sha256(data).hexdigest(),"source_integrity_verified":True,"rights_verified":False,"labels_verified":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary",required=True,type=Path);p.add_argument("--library",required=True,type=Path)
    p.add_argument("--trusted-policy",type=Path,help="Require trusted authors under this local policy")
    sub=p.add_subparsers(dest="action",required=True)
    b=sub.add_parser("build");b.add_argument("selection",type=Path);b.add_argument("output",type=Path)
    v=sub.add_parser("verify");v.add_argument("dataset",type=Path)
    a=p.parse_args()
    result=build(a.binary.resolve(strict=True),a.library,a.selection,a.output,a.trusted_policy) if a.action=="build" else verify(a.binary.resolve(strict=True),a.library,a.dataset,a.trusted_policy)
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
