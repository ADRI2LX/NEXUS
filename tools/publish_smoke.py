"""Exercise signed publishing via real HTTP and Rust, including rejected requests."""
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from urllib.parse import urlencode
from http.server import HTTPServer
import hub
from assistant import NoRedirect

def main(binary):
    binary=pathlib.Path(binary).resolve(strict=True)
    with tempfile.TemporaryDirectory() as name:
        root=pathlib.Path(name);lib=root/"library";key=root/"author.key"
        subprocess.run([str(binary),"keygen",str(key)],check=True,capture_output=True,timeout=30)
        for enabled in (False,True):
            with HTTPServer(("127.0.0.1",0),hub.make_handler(binary,lib,publish_key=key if enabled else None)) as server:
                worker=threading.Thread(target=server.serve_forever,daemon=True)
                worker.start()
                origin=f"http://127.0.0.1:{server.server_port}"
                opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
                def request(path,fields=None,origin_header=None):
                    data=urlencode(fields).encode() if fields is not None else None
                    headers={"Origin":origin_header} if origin_header else {}
                    req=urllib.request.Request(origin+path,data=data,headers=headers)
                    try:
                        with opener.open(req,timeout=30) as r:return r.status,r.read().decode(),r.headers
                    except urllib.error.HTTPError as e:
                        with e:return e.code,e.read().decode(),e.headers
                try:
                    status,body,_=request("/compose")
                    if not enabled:
                        assert status==404
                        assert request("/compose",{"title":"A","text":"B"},origin)[0]==404
                        continue
                    assert status==200
                    token=re.search(r'name="csrf" value="([0-9a-f]{64})"',body).group(1)
                    fields={"csrf":token,"title":"New lesson","text":"A signed text <script>unsafe</script>"}
                    assert request("/compose",fields,"https://evil.invalid")[0]==403
                    assert request("/compose",dict(fields,csrf="wrong"),origin)[0]==403
                    assert request("/compose",dict(fields,parent="bad"),origin)[0]==400
                    status,_,headers=request("/compose",fields,origin)
                    assert status==303
                    location=headers["Location"]
                    assert re.fullmatch(r"/document\?id=[0-9a-f]{64}",location)
                    status,body,_=request(location)
                    assert status==200 and "New lesson" in body and "&lt;script&gt;" in body
                    assert "<script>" not in body
                    assert request("/compose",dict(fields,title="Revision two",parent=location.split("=")[1]),origin)[0]==303
                finally:
                    server.shutdown();worker.join(timeout=5)
        report=subprocess.run([str(binary),"audit",str(lib)],check=True,capture_output=True,text=True,encoding="utf-8",timeout=30)
        import json
        assert json.loads(report.stdout)["revisions"]==2
    print("Signed web publishing smoke test passed")
if __name__=="__main__":main(sys.argv[1])
