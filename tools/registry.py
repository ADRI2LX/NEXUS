"""Content-addressed local registry for evaluated NEXUS classifiers.
Local operator approval only. Evaluation metadata is not independently attested.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import learning

ID=re.compile(r"[0-9a-f]{64}")
def parse(data):
    obj=json.loads(data)
    if not isinstance(obj,dict) or not isinstance(obj.get("model"),dict) or not isinstance(obj.get("evaluation"),dict):
        raise ValueError("invalid candidate")
    m,e=obj["model"],obj["evaluation"]
    if m.get("format") not in ("nexus-mlp-v1","nexus-naive-bayes-v1") or e.get("status")!="candidate_only":raise ValueError("unsupported model or status")
    for name in ("accuracy","majority_baseline"):
        v=e.get(name)
        if type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1:raise ValueError("invalid metric")
    n=e.get("test_samples",e.get("samples"))
    if type(n) is not int or n<1:raise ValueError("invalid test sample count")
    for name in ("training_sha256","test_sha256"):
        if not isinstance(e.get(name),str) or not ID.fullmatch(e[name]):raise ValueError("invalid dataset digest")
    if e["training_sha256"]==e["test_sha256"]:raise ValueError("identical dataset digests")
    return obj

def register(root,path):
    data=learning.bounded_read(path,learning.MAX_MODEL_BYTES)
    parse(data)
    ident=hashlib.sha256(data).hexdigest()
    folder=Path(root)/"candidates"
    folder.mkdir(parents=True,exist_ok=True)
    dest=folder/(ident+".json")
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as handle:
        tmp=Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            try:os.link(tmp,dest)
            except FileExistsError:
                if learning.bounded_read(dest,learning.MAX_MODEL_BYTES)!=data:raise ValueError("candidate collision or corruption")
        finally:tmp.unlink(missing_ok=True)
    return ident

def read(root,ident):
    if not ID.fullmatch(ident):raise ValueError("invalid model ID")
    data=learning.bounded_read(Path(root)/"candidates"/(ident+".json"),learning.MAX_MODEL_BYTES)
    if hashlib.sha256(data).hexdigest()!=ident:raise ValueError("candidate integrity failure")
    return parse(data)

def inventory(root):
    folder=Path(root)/"candidates"
    rows=[]
    if not folder.exists():return rows
    for p in sorted(folder.glob("*.json")):
        ident=p.stem
        if not ID.fullmatch(ident):continue
        c=read(root,ident)
        rows.append({"id":ident,"format":c["model"]["format"],"evaluation":c["evaluation"]})
    return rows

@contextmanager
def activation_lock(root):
    lock=Path(root)/".activation-lock"
    fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    try:
        os.close(fd)
        yield
    finally:lock.unlink()

def write_active(root,record):
    root=Path(root)
    data=json.dumps(record,ensure_ascii=False,allow_nan=False,separators=(",",":"))
    if len(data.encode("utf-8"))>learning.MAX_MODEL_BYTES:raise ValueError("active record exceeds limit")
    with tempfile.NamedTemporaryFile(dir=root,delete=False,mode="w",encoding="utf-8") as handle:
        tmp=Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.replace(tmp,root/"active.json")
        finally:tmp.unlink(missing_ok=True)

def activate(root,ident,min_samples=100,min_accuracy=0.8):
    if min_samples<1 or not 0<=min_accuracy<=1:raise ValueError("invalid policy")
    e=read(root,ident)["evaluation"]
    if e.get("test_samples",e.get("samples"))<min_samples or e["accuracy"]<min_accuracy or e["accuracy"]<=e["majority_baseline"]:
        raise ValueError("candidate does not satisfy local policy")
    root=Path(root)
    with activation_lock(root):
        prior=active(root)
        if prior and "controlled_review_sha256" in prior:raise ValueError("controlled activation required")
        write_active(root,{"id":ident,"min_samples":min_samples,"min_accuracy":min_accuracy,"evaluation_attested":False})
    return ident

def active(root):
    path=Path(root)/"active.json"
    if not path.exists():return None
    record=json.loads(learning.bounded_read(path,learning.MAX_MODEL_BYTES))
    read(root,record["id"])
    return record

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",required=True,type=Path)
    sub=p.add_subparsers(dest="mode",required=True)
    reg=sub.add_parser("register")
    reg.add_argument("file")
    sub.add_parser("list")
    sub.add_parser("active")
    show=sub.add_parser("show")
    show.add_argument("id")
    use=sub.add_parser("activate")
    use.add_argument("id")
    use.add_argument("--min-samples",type=int,default=100)
    use.add_argument("--min-accuracy",type=float,default=0.8)
    a=p.parse_args()
    if a.mode=="register":result={"id":register(a.root,a.file)}
    elif a.mode=="list":result=inventory(a.root)
    elif a.mode=="show":result=read(a.root,a.id)["evaluation"]
    elif a.mode=="active":result=active(a.root)
    else:result={"id":activate(a.root,a.id,a.min_samples,a.min_accuracy)}
    print(json.dumps(result,indent=2,ensure_ascii=False))
if __name__=="__main__":main()
