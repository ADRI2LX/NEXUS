"""End-to-end HTTP smoke test for the local read-only browser."""
import pathlib
import subprocess
import sys
import tempfile
import threading
import urllib.request
import urllib.error
from http.server import HTTPServer
import hub
import sdk

def main(binary):
    binary=pathlib.Path(binary).resolve(strict=True)
    with tempfile.TemporaryDirectory() as root:
        root=pathlib.Path(root)
        library=root/"library"
        key=root/"key"
        document=root/"lesson.txt"
        document.write_text("Water and science. <script>untrusted</script>",encoding="utf-8")
        def run(*args):
            return subprocess.run([str(binary),*map(str,args)],check=True,capture_output=True,text=True,encoding="utf-8",timeout=30).stdout.strip()
        run("keygen",key)
        revision=run("publish",library,key,"Water lesson",document,"--source","https://example.org")
        with HTTPServer(("127.0.0.1",0),hub.make_handler(binary,library)) as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            url=f"http://127.0.0.1:{server.server_port}"
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            def request(path,host=None):
                req=urllib.request.Request(url+path,headers={"Host":host} if host else {})
                try:
                    with opener.open(req,timeout=30) as response:
                        return response.status,response.read().decode(),response.headers
                except urllib.error.HTTPError as e:
                    return e.code,"",e.headers
            try:
                status,body,_=request("/")
                assert status==200 and "Knowledge without boundaries" in body and "Water lesson" in body
                status,body,_=request("/library")
                assert status==200 and revision[:16] in body and "1 revisions" in body
                status,body,_=request("/assistant?q=water")
                assert status==200 and "Retrieved evidence" in body and "Water lesson" in body
                status,body,_=request("/verification?expr=2%203%20%2B&expected=5")
                assert status==200 and "Result matches" in body
                status,body,_=request("/verification?expr=2%203%20%2B&expected=6")
                assert status==200 and "Result differs" in body
                status,body,_=request("/verification?science=fraction%201%203%201%206%20%2B")
                assert status==200 and "Exact result" in body and "<pre>1/2</pre>" in body
                status,body,_=request("/verification?science=fraction%201%200%201%206%20%2B")
                assert status==200 and "Invalid scientific expression" in body
                status,body,_=request("/integrity")
                assert status==200 and "No issues detected" in body
                status,body,_=request("/network")
                assert status==200 and "No live peer telemetry" in body
                status,body,_=request("/?q=water")
                assert status==200 and revision in body and "Read document" in body
                status,body,headers=request("/document?id="+revision)
                assert status==200 and "Water and science" in body and "&lt;script&gt;" in body
                assert "<script>" not in body and "https://example.org" in body
                assert headers.get("Content-Security-Policy")
                status,body,_=request("/provenance?id="+revision)
                assert status==200 and "Provenance graph" in body and "Water lesson" in body
                status,body,_=request("/translate?source=fr&target=sw&text=Merci")
                assert status==200 and "Asante" in body
                status,body,_=request("/translate?source=fr&target=sw&text=unknown")
                assert status==200 and "Phrase unavailable" in body
                status,body,_=request("/library?q=water&mode=vector")
                assert status==200 and "TF-IDF vector search" in body and "Water lesson" in body
                status,body,_=request("/models")
                assert status==200 and "AI model registry" in body and "No registered models" in body
                client=sdk.Client(server.server_port)
                assert client.version()["api_version"]==1
                assert client.browse()["total"]==1
                assert client.search("water")[0]["id"]==revision
                assert client.document(revision)["title"]=="Water lesson"
                assert client.provenance(revision)["root"]==revision
                assert not client.audit()["issues"]
                assert request("/api/v1/document?id=bad")[0]==400
                assert request("/api/v1/browse?limit=101")[0]==400
                assert request("/api/v1/missing")[0]==404
                assert request("/document?id=bad")[0]==400
                assert request("/",host="untrusted.invalid")[0]==403
            finally:
                server.shutdown()
                worker.join(timeout=5)
    print("NEXUS browser smoke test passed")

if __name__=="__main__":
    main(sys.argv[1])
