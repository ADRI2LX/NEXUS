"""Portable offline library exchange. ZIP containers are untrusted; Rust verifies imported revisions."""
import argparse
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import zipfile

OBJECT=re.compile(r"^(objects|revisions)/[0-9a-f]{64}$")
LIMIT=64*1024*1024
MAX_TOTAL=2*1024*1024*1024
MAX_FILES=8192

def command(binary,*args):
    return subprocess.run([str(binary),*map(str,args)],check=True,capture_output=True,text=True,encoding="utf-8",timeout=600).stdout

def export_bundle(binary,library,output):
    library=Path(library).resolve(strict=True)
    output=Path(output).resolve()
    if output.is_relative_to(library):
        raise ValueError("bundle must be outside source library")
    command(binary,"audit",library)
    entries=[]
    total=0
    for folder in ("objects","revisions"):
        for path in sorted((library/folder).iterdir()):
            name=folder+"/"+path.name
            if not OBJECT.fullmatch(name):
                continue
            meta=path.lstat()
            if not stat.S_ISREG(meta.st_mode) or meta.st_size>LIMIT:
                raise ValueError("invalid object")
            total+=meta.st_size
            entries.append((path,name))
            if len(entries)>MAX_FILES or total>MAX_TOTAL:
                raise ValueError("bundle exceeds limits")
    with tempfile.NamedTemporaryFile(dir=output.parent,delete=False) as tmp:
        temporary=Path(tmp.name)
    try:
        with zipfile.ZipFile(temporary,"w",compression=zipfile.ZIP_STORED) as archive:
            for path,name in entries:
                archive.write(path,name)
        with temporary.open("r+b") as handle:
            os.fsync(handle.fileno())
        os.link(temporary,output)
    finally:
        temporary.unlink(missing_ok=True)
    return len(entries)

def export_selected(binary,library,output,revisions):
    library=Path(library).resolve(strict=True)
    output=Path(output).resolve()
    if output.is_relative_to(library):raise ValueError("bundle must be outside source library")
    if not 1<=len(revisions)<=128 or any(not re.fullmatch(r"[0-9a-f]{64}",r) for r in revisions):
        raise ValueError("invalid revision selection")
    with tempfile.TemporaryDirectory(prefix="nexus-selection-") as name:
        stage=Path(name)/"library"
        command(binary,"exchange",library,stage,*revisions)
        return export_bundle(binary,stage,output)

def unpack(bundle,staging):
    names=set()
    total=0
    with zipfile.ZipFile(bundle) as archive:
        entries=archive.infolist()
        if len(entries)>MAX_FILES:raise ValueError("too many files")
        for info in entries:
            mode=info.external_attr>>16
            kind=stat.S_IFMT(mode)
            if (not OBJECT.fullmatch(info.filename) or info.filename in names or info.is_dir()
                or kind not in (0,stat.S_IFREG) or info.file_size>LIMIT or info.flag_bits&1
                or info.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED)):
                raise ValueError("invalid archive entry")
            names.add(info.filename)
            total+=info.file_size
            if total>MAX_TOTAL:raise ValueError("bundle exceeds limits")
        for info in entries:
            destination=staging/info.filename
            size=0
            with archive.open(info) as source,destination.open("xb") as target:
                while True:
                    block=source.read(256*1024)
                    if not block:break
                    size+=len(block)
                    if size>info.file_size or size>LIMIT:raise ValueError("invalid entry size")
                    target.write(block)
            if size!=info.file_size:raise ValueError("truncated entry")

def import_bundle(binary,bundle,destination):
    destination=Path(destination).resolve()
    with tempfile.TemporaryDirectory(prefix="nexus-bundle-") as name:
        staging=Path(name)
        (staging/"objects").mkdir()
        (staging/"revisions").mkdir()
        unpack(bundle,staging)
        command(binary,"audit",staging)
        return command(binary,"sync-history",staging,destination).strip()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary",required=True,type=Path)
    sub=p.add_subparsers(dest="mode",required=True)
    ex=sub.add_parser("export")
    ex.add_argument("library",type=Path)
    ex.add_argument("output",type=Path)
    ex.add_argument("--revision",action="append",default=[],help="Select a revision and all ancestors; repeat to include several")
    im=sub.add_parser("import")
    im.add_argument("bundle",type=Path)
    im.add_argument("destination",type=Path)
    a=p.parse_args()
    binary=a.binary.resolve(strict=True)
    if a.mode=="export":
        count=export_selected(binary,a.library,a.output,a.revision) if a.revision else export_bundle(binary,a.library,a.output)
        print("Exported",count,"objects and revision files")
    else:print(import_bundle(binary,a.bundle,a.destination))
if __name__=="__main__":
    main()
