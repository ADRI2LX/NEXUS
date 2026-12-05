"""Download an explicitly requested signed NEXUS release asset; never install it."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request
from urllib.parse import urlsplit,quote

REPO="https://github.com/ADRI2LX/NEXUS/releases/download/"
ASSET_HOSTS={"release-assets.githubusercontent.com","objects.githubusercontent.com"}
LIMIT=2*1024*1024*1024

def allowed_url(url):
    p=urlsplit(url)
    return p.scheme=="https" and p.username is None and p.password is None and p.port in (None,443) and not p.fragment and (url.startswith(REPO) or p.hostname in ASSET_HOSTS)

class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed_url(newurl):raise ValueError("update redirect outside permitted HTTPS release hosts")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def engine(binary,*args):
    result=subprocess.run([str(binary),*map(str,args)],check=True,capture_output=True,encoding="utf-8",timeout=120)
    return json.loads(result.stdout)

def download(binary,manifest,pin,platform,output_dir,*,opener=None):
    binary=Path(binary).resolve(strict=True);output_dir=Path(output_dir).resolve(strict=True)
    if not output_dir.is_dir():raise ValueError("destination must be an existing directory")
    with tempfile.TemporaryDirectory(dir=output_dir,prefix=".nexus-update-") as work:
        # Freeze the exact signed manifest checked, rather than re-reading a mutable input.
        snapshot=Path(work)/"manifest.json"
        with Path(manifest).open("rb") as src:data=src.read(16385)
        if len(data)>16384:raise ValueError("manifest too large")
        snapshot.write_bytes(data)
        current=subprocess.run([str(binary),"version"],check=True,capture_output=True,encoding="utf-8",timeout=20).stdout.strip()
        check=engine(binary,"check-update",snapshot,pin,current,platform)
        if check["status"]!="update_available":raise ValueError("release is not newer than installed engine")
        filename=check["artifact"];size=check["bytes"]
        if Path(filename).name!=filename or filename in (".","..") or type(size) is not int or not 0<size<=LIMIT:raise ValueError("invalid release asset")
        target=output_dir/filename
        if os.path.lexists(target):raise FileExistsError(target)
        url=REPO+"v"+quote(check["version"],safe="")+"/"+quote(filename,safe="")
        if not allowed_url(url):raise ValueError("invalid release URL")
        client=opener or urllib.request.build_opener(urllib.request.ProxyHandler({}),Redirect())
        path=Path(work)/filename
        start=time.monotonic();total=0
        with client.open(urllib.request.Request(url,headers={"Accept-Encoding":"identity","User-Agent":"NEXUS-verified-update"}),timeout=15) as response:
            if not allowed_url(response.geturl()) or response.status!=200:raise ValueError("unexpected release response")
            if response.headers.get("Content-Encoding","identity").lower()!="identity":raise ValueError("encoded release response rejected")
            length=response.headers.get("Content-Length")
            if length is not None and int(length)!=size:raise ValueError("release size mismatch")
            with path.open("xb") as out:
                while True:
                    if time.monotonic()-start>900:raise TimeoutError("download deadline")
                    chunk=response.read(min(65536,size-total+1))
                    if not chunk:break
                    total+=len(chunk)
                    if total>size:raise ValueError("release exceeds signed size")
                    out.write(chunk)
                if total!=size:raise ValueError("incomplete release")
                out.flush();os.fsync(out.fileno())
        verified=engine(binary,"verify-update-package",snapshot,pin,current,platform,path)
        if not verified["package_verified"]:raise ValueError("release verification failed")
        # No overwrite; fail closed if destination filesystem lacks hard-link support.
        os.link(path,target)
        return {"file":str(target),"version":check["version"],"package_verified":True,"installed":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary",required=True,type=Path);p.add_argument("--manifest",required=True,type=Path);p.add_argument("--signer",required=True);p.add_argument("--platform",choices=["windows","linux","macos","android","ios","web"],required=True);p.add_argument("--output",required=True,type=Path)
    a=p.parse_args();print(json.dumps(download(a.binary,a.manifest,a.signer,a.platform,a.output),indent=2))
if __name__=="__main__":main()
