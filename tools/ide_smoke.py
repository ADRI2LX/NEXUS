"""Exercise real local HTTP IDE editing, conflict rejection and explicit signing."""
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import urllib.request
import urllib.error
from urllib.parse import urlencode
from http.server import HTTPServer
import hub
import sdk
from assistant import NoRedirect

def main(binary):
    binary=pathlib.Path(binary).resolve(strict=True)
    with tempfile.TemporaryDirectory() as name:
        root=pathlib.Path(name);lib=root/"library";key=root/"key"
        subprocess.run([str(binary),"keygen",str(key)],check=True,capture_output=True,timeout=30)
        with HTTPServer(("127.0.0.1",0),hub.make_handler(binary,lib,publish_key=key,workspace_db=root/"ide.db")) as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            origin=f"http://127.0.0.1:{server.server_port}"
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
            def request(path,fields=None,site=None):
                req=urllib.request.Request(origin+path,data=urlencode(fields).encode() if fields is not None else None,headers={"Origin":site or origin} if fields is not None else {})
                try:
                    with opener.open(req,timeout=30) as r:return r.status,r.read().decode("utf-8"),r.headers
                except urllib.error.HTTPError as e:
                    with e:return e.code,e.read().decode("utf-8"),e.headers
            try:
                status,body,_=request("/ide")
                assert status==200 and "Create project" in body
                token=re.search(r'name="csrf" value="([0-9a-f]{64})"',body).group(1)
                fields={"csrf":token,"action":"project","name":"Research"}
                assert request("/ide",fields,"https://evil.invalid")[0]==403
                assert request("/ide",dict(fields,csrf="wrong"))[0]==403
                status,_,headers=request("/ide",fields)
                assert status==303
                project=headers["Location"].split("=")[1]
                assert re.fullmatch("[0-9a-f]{32}",project)
                fields={"csrf":token,"action":"save","project":project,"id":"","version":"0","title":"Éducation","body":"# Science\n<script>bad</script>"}
                status,_,headers=request("/ide",fields)
                assert status==303
                location=headers["Location"];ident=location.split("=")[1]
                status,body,_=request(location)
                assert status==200 and "<h2>Science</h2>" in body and "&lt;script&gt;" in body
                assert "<script>" not in body
                update=dict(fields,id=ident,version="1",body="Updated knowledge")
                assert request("/ide",update)[0]==303
                status,body,_=request("/ide",dict(update,body="Stale private edit"))
                assert status==409 and "Stale private edit" in body
                assert "Updated knowledge" in request(location)[1]
                assert request("/ide",{"csrf":token,"action":"archive","id":ident,"version":"2"})[0]==303
                assert "Éducation" not in request("/ide?project="+project)[1]
                assert "Éducation" in request("/ide?project="+project+"&archived=1")[1]
                assert request("/ide",{"csrf":token,"action":"restore","id":ident,"version":"3"})[0]==303
                status,body,_=request("/ide/history?id="+ident+"&previous=1")
                assert status==200 and "Restore this version" in body and "&lt;script&gt;" in body
                assert request("/ide",{"csrf":token,"action":"restore-version","id":ident,"version":"3","previous":"1"})[0]==409
                assert request("/ide",{"csrf":token,"action":"restore-version","id":ident,"version":"4","previous":"1"})[0]==303
                assert "<h2>Science</h2>" in request(location)[1]
                assert request("/ide",{"csrf":token,"action":"restore-version","id":ident,"version":"5","previous":"2"})[0]==303
                assert sdk.Client(server.server_port).browse()["total"]==0
                status,body,_=request("/compose?draft="+ident)
                assert status==200 and "Updated knowledge" in body
                status,_,headers=request("/compose",{"csrf":token,"title":"Éducation","text":"Updated knowledge"})
                assert status==303 and headers["Location"].startswith("/document?id=")
                assert sdk.Client(server.server_port).browse()["total"]==1
            finally:server.shutdown();worker.join(timeout=5)
    print("IDE workspace end-to-end test passed")
if __name__=="__main__":main(sys.argv[1])
