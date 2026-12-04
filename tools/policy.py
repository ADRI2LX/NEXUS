"""Optional author policy for assistant retrieval. Trust is not factual verification."""
import json
import re
import subprocess
from pathlib import Path
ID=re.compile(r"[0-9a-f]{64}")
def load(path):
    with Path(path).open("rb") as f:raw=f.read(1024*1024+1)
    if len(raw)>1024*1024:raise ValueError("trust policy too large")
    data=json.loads(raw)
    if not isinstance(data,dict) or not isinstance(data.get("authors"),dict):raise ValueError("invalid policy")
    authors=data["authors"]
    if any(not ID.fullmatch(k) or v not in ("trusted","blocked","unknown") for k,v in authors.items()):raise ValueError("invalid author status")
    return authors
def filter_sources(binary,library,sources,path,trusted_only=False):
    authors=load(path)
    result=[]
    for s in sources:
        ident=s["revision_id"]
        if not ID.fullmatch(ident):raise ValueError("invalid revision ID")
        raw=subprocess.run([str(binary),"read-document",str(library),ident],capture_output=True,check=True,text=True,encoding="utf-8",timeout=30).stdout
        doc=json.loads(raw)
        if doc["id"]!=ident or not ID.fullmatch(doc["author"]):raise ValueError("invalid engine result")
        status=authors.get(doc["author"],"unknown")
        if status=="blocked" or (trusted_only and status!="trusted"):continue
        result.append(dict(s,author_fingerprint=doc["author"],author_status=status))
    return result
