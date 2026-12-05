"""Package a tested portable desktop build and record its exact SHA-256.

Unsigned build evidence, not a release signature or reproducibility claim.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tarfile
import tempfile
import zipfile

def package(source,output,version,platform,commit):
    source=Path(source).resolve(strict=True);output=Path(output).resolve(strict=True)
    if not source.is_dir() or not output.is_dir() or output.is_relative_to(source):
        raise ValueError("distinct existing source and output directories required")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",version) or not re.fullmatch(r"[0-9a-f]{40}",commit):
        raise ValueError("invalid version or source commit")
    if platform not in ("windows","linux","macos"):raise ValueError("invalid platform")
    launcher=source/("Nexus.exe" if platform=="windows" else "Nexus")
    if not launcher.is_file() or launcher.is_symlink():raise ValueError("launcher missing")
    items=sorted(source.rglob("*"),key=lambda p:p.relative_to(source).as_posix())
    if len(items)>20000:raise ValueError("package file count exceeds limit")
    total=0
    for p in items:
        info=p.lstat()
        if stat.S_ISLNK(info.st_mode):
            target=os.readlink(p)
            if platform=="windows" or os.path.isabs(target) or not p.resolve(strict=True).is_relative_to(source):
                raise ValueError("unsupported or escaping package symlink")
        elif stat.S_ISREG(info.st_mode):
            total+=info.st_size
            if total>2*1024**3:raise ValueError("package content exceeds limit")
        elif not stat.S_ISDIR(info.st_mode):raise ValueError("unsupported package entry")
    name=f"NEXUS-{version}-{platform}"+(".zip" if platform=="windows" else ".tar.gz")
    manifest=output/(name+".json");target=output/name
    if os.path.lexists(target) or os.path.lexists(manifest):raise FileExistsError("package already exists")
    with tempfile.TemporaryDirectory(dir=output,prefix=".nexus-release-") as tmp:
        archive=Path(tmp)/name
        if platform=="windows":
            with zipfile.ZipFile(archive,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
                for p in items:
                    z.write(p,"Nexus/"+p.relative_to(source).as_posix())
        else:
            with tarfile.open(archive,"x:gz",dereference=False) as t:
                t.add(source,arcname="Nexus",recursive=False)
                for p in items:t.add(p,arcname="Nexus/"+p.relative_to(source).as_posix(),recursive=False)
        h=hashlib.sha256()
        with archive.open("rb") as f:
            for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
        record={"format":"nexus-build-evidence-v1","version":version,"platform":platform,"commit":commit,"artifact":name,"bytes":archive.stat().st_size,"sha256":h.hexdigest(),"signed":False}
        evidence=Path(tmp)/"evidence.json";evidence.write_text(json.dumps(record,indent=2)+"\n",encoding="utf-8")
        # No replacement; if second link fails, remove only the first link created here.
        os.link(archive,target)
        try:os.link(evidence,manifest)
        except BaseException:
            target.unlink()
            raise
        return record

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",required=True);p.add_argument("--output",required=True)
    p.add_argument("--version",required=True);p.add_argument("--platform",required=True);p.add_argument("--commit",required=True)
    a=p.parse_args();print(json.dumps(package(a.source,a.output,a.version,a.platform,a.commit),indent=2))
if __name__=="__main__":main()
