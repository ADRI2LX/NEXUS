"""Explicit opt-in local publishing with a dedicated raw signing key.
The browser never accepts a key path, file upload, or arbitrary command.
"""
import pathlib
import re
import stat
import subprocess
import tempfile
from urllib.parse import parse_qs

ID=re.compile(r"[0-9a-f]{64}")
MAX_BODY=256*1024
def key_path(path,library):
    p=pathlib.Path(path)
    if not stat.S_ISREG(p.lstat().st_mode) or p.stat().st_size!=32:
        raise ValueError("web publishing requires a dedicated raw 32-byte key")
    if p.resolve().is_relative_to(pathlib.Path(library).resolve()):
        raise ValueError("signing key must be outside the shared library")
    return p.resolve()
def parse(raw):
    if len(raw)>MAX_BODY:raise ValueError("form too large")
    fields=parse_qs(raw.decode("utf-8"),keep_blank_values=True,max_num_fields=8,encoding="utf-8",errors="strict")
    if set(fields)-{"csrf","title","text","parent","source"} or any(len(v)!=1 for v in fields.values()):
        raise ValueError("invalid form fields")
    return {k:v[0] for k,v in fields.items()}
def publish(binary,library,key,fields):
    title=fields.get("title","").strip()
    text=fields.get("text","")
    parent=fields.get("parent","").strip()
    source=fields.get("source","").strip()
    if not title or len(title)>200 or not text.strip() or len(text.encode())>128*1024:
        raise ValueError("invalid title or document text")
    if parent and not ID.fullmatch(parent):raise ValueError("invalid parent ID")
    if len(source)>2048 or "\n" in source or "\r" in source or source.startswith("urn:nexus:"):raise ValueError("invalid source")
    key=key_path(key,library)
    with tempfile.TemporaryDirectory(prefix="nexus-publish-") as name:
        doc=pathlib.Path(name)/"text.txt"
        doc.write_text(text,encoding="utf-8")
        args=[str(binary),"publish",str(library),str(key),title,str(doc)]
        if parent:args.extend(["--parent",parent])
        if source:args.extend(["--source",source])
        p=subprocess.run(args,check=True,capture_output=True,text=True,encoding="utf-8",timeout=30,stdin=subprocess.DEVNULL)
    ident=p.stdout.strip()
    if not ID.fullmatch(ident):raise ValueError("invalid engine response")
    return ident
