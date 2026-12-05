"""Exercise signed calculation reproduction using the actual local web and SDK."""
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
    with tempfile.TemporaryDirectory() as name:
        root=pathlib.Path(name);library=root/"library";key=root/"key"
        def run(*args):return subprocess.run([str(binary),*map(str,args)],check=True,capture_output=True,encoding="utf-8",timeout=30).stdout.strip()
        run("keygen",key)
        revision=run("publish-experiment",library,key,"Example","2 3 + 4 *","20")
        with HTTPServer(("127.0.0.1",0),hub.make_handler(binary,library)) as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            base=f"http://127.0.0.1:{server.server_port}"
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            def page(path):
                with opener.open(base+path,timeout=30) as r:return r.read().decode("utf-8")
            try:
                assert "Reproduce signed experiment" in page("/document?id="+revision)
                assert "Result matches" in page("/experiment?id="+revision)
                result=sdk.Client(server.server_port).experiment(revision)
                assert result["actual"]==20 and result["matches"] and result["revision"]==revision
                try:page("/api/v1/experiment?id=bad")
                except urllib.error.HTTPError as e:assert e.code==400
                else:raise AssertionError("invalid revision accepted")
            finally:server.shutdown();worker.join(timeout=5)
    print("Signed experiment HTTP/SDK smoke test passed")
if __name__=="__main__":main(sys.argv[1])
