"""Optional local neural retrieval with a bounded, rebuildable index.

Requires an independently installed Ollama embedding model. No automatic pulls.
The local service must itself be configured for offline operation.
"""
import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import urllib.request
from assistant import NoRedirect

MAX_DOCS=256
MAX_PASSAGES=1024
MAX_DIM=4096
MAX_INDEX=96*1024*1024
MAX_RESPONSE=8*1024*1024
PASSAGE=1200
STEP=1000
ID=re.compile(r"[0-9a-f]{64}")
MODEL=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}")

def model_name(model):
    if not isinstance(model,str) or not MODEL.fullmatch(model) or "cloud" in model.lower():
        raise ValueError("expected an explicitly installed local model name")
    return model

def unit(vector):
    if not isinstance(vector,list) or not 1<=len(vector)<=MAX_DIM or any(type(x) not in (float,int) or not math.isfinite(x) or abs(x)>1e12 for x in vector):
        raise ValueError("invalid embedding")
    norm=math.sqrt(sum(x*x for x in vector))
    if norm<=1e-20:raise ValueError("zero embedding")
    return [x/norm for x in vector]

def embed(model,texts):
    model_name(model)
    if not 1<=len(texts)<=8 or any(not isinstance(t,str) or not t.strip() or len(t)>4096 for t in texts):
        raise ValueError("invalid embedding batch")
    body=json.dumps({"model":model,"input":texts,"truncate":False}).encode()
    req=urllib.request.Request("http://127.0.0.1:11434/api/embed",data=body,headers={"Content-Type":"application/json"})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open(req,timeout=120) as response:
        raw=response.read(MAX_RESPONSE+1)
    if len(raw)>MAX_RESPONSE:raise ValueError("embedding response too large")
    result=json.loads(raw)
    vectors=result.get("embeddings")
    if not isinstance(vectors,list) or len(vectors)!=len(texts):raise ValueError("invalid embedding batch response")
    return [unit(v) for v in vectors]

def cli(binary,*args):
    p=subprocess.run([str(binary),*map(str,args)],check=True,capture_output=True,text=True,encoding="utf-8",timeout=30)
    return json.loads(p.stdout)

def passages(text):
    for start in range(0,min(len(text),PASSAGE+3*STEP),STEP):
        segment=text[start:start+PASSAGE]
        if segment.strip():yield start,segment
        if start+PASSAGE>=len(text):break

def collect(binary,library):
    offset=0
    while True:
        page=cli(binary,"browse",library,offset,100)
        if page["total"]>MAX_DOCS:raise ValueError("neural index limited to 256 revisions")
        for row in page["entries"]:
            if row["attachment"]:continue
            doc=cli(binary,"read-document",library,row["id"])
            if doc["kind"]!="text":continue
            for start,segment in passages(doc["text"]):
                yield {"id":doc["id"],"title":doc["title"][:300],"start":start,"text":segment}
        offset+=len(page["entries"])
        if offset>=page["total"]:break
        if not page["entries"]:raise ValueError("inconsistent library pagination")

def build(binary,library,path,model):
    model_name(model)
    library=Path(library).resolve()
    rows=list(collect(binary,library))
    if len(rows)>MAX_PASSAGES:raise ValueError("too many passages")
    dim=None
    for start in range(0,len(rows),8):
        batch=rows[start:start+8]
        vectors=embed(model,[r["title"]+"\n"+r["text"] for r in batch])
        if len(vectors)!=len(batch):raise ValueError("embedding count mismatch")
        for row,vec in zip(batch,vectors):
            if dim is None:dim=len(vec)
            if len(vec)!=dim:raise ValueError("inconsistent embedding dimension")
            row["vector"]=vec
    payload={"format":"nexus-neural-index-v1","library":str(library),"model":model,"dimension":dim,"rows":rows}
    data=json.dumps(payload,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    if len(data)>MAX_INDEX:raise ValueError("index too large")
    path=Path(path)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        tmp=Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(tmp,path)
        finally:tmp.unlink(missing_ok=True)
    return {"passages":len(rows),"dimension":dim,"model":model}

def load(path,library,model):
    with Path(path).open("rb") as f:data=f.read(MAX_INDEX+1)
    if len(data)>MAX_INDEX:raise ValueError("index too large")
    index=json.loads(data)
    if index.get("format")!="nexus-neural-index-v1" or index.get("library")!=str(Path(library).resolve()) or index.get("model")!=model:
        raise ValueError("index model or library mismatch; rebuild")
    if not isinstance(index.get("rows"),list) or len(index["rows"])>MAX_PASSAGES:
        raise ValueError("invalid index rows")
    return index

def search(binary,library,path,model,query,limit=8):
    model_name(model)
    if not 1<=limit<=20 or not query.strip() or len(query)>2000:raise ValueError("invalid query")
    index=load(path,library,model)
    if not index["rows"]:return []
    q=embed(model,[query])[0]
    if len(q)!=index["dimension"]:raise ValueError("embedding dimensions changed; rebuild")
    scored=[]
    for row in index["rows"]:
        vec=unit(row["vector"])
        if len(vec)!=len(q) or not ID.fullmatch(row["id"]) or type(row["start"]) is not int or row["start"]<0:raise ValueError("invalid index row")
        score=sum(x*y for x,y in zip(q,vec))
        if score>0:scored.append((score,row))
    scored.sort(key=lambda x:(-x[0],x[1]["id"],x[1]["start"]))
    results=[]
    seen=set()
    for score,row in scored[:limit*4]:
        if row["id"] in seen:continue
        doc=cli(binary,"read-document",library,row["id"])
        if doc["kind"]!="text":continue
        actual=doc["text"][row["start"]:row["start"]+PASSAGE]
        if actual!=row["text"] or doc["title"][:300]!=row["title"]:raise ValueError("stale or altered index; rebuild")
        seen.add(row["id"])
        results.append({"id":row["id"],"title":doc["title"],"excerpt":actual,"similarity":max(-1,min(1,score))})
        if len(results)>=limit:break
    return results

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary",required=True,type=Path)
    p.add_argument("--library",required=True,type=Path)
    p.add_argument("--index",required=True,type=Path)
    p.add_argument("--model",required=True)
    sub=p.add_subparsers(dest="mode",required=True)
    sub.add_parser("build")
    s=sub.add_parser("search")
    s.add_argument("query")
    a=p.parse_args()
    binary=a.binary.resolve(strict=True)
    if a.mode=="build":result=build(binary,a.library,a.index,a.model)
    else:result=search(binary,a.library,a.index,a.model,a.query)
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
