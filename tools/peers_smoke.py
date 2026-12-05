"""Verify local registry rendering, revocation refresh and escaping with the real engine."""
import pathlib,subprocess,sys,tempfile,threading,urllib.request
from http.server import HTTPServer
import hub
def main(binary):
    binary=pathlib.Path(binary).resolve(strict=True)
    with tempfile.TemporaryDirectory() as name:
        root=pathlib.Path(name);lib=root/"library";lib.mkdir();db=root/"peers.db"
        def run(*args):return subprocess.run([str(binary),*map(str,args)],check=True,capture_output=True,encoding="utf-8",timeout=20)
        ident="a"*64;pin="b"*64
        run("peer-approve",db,ident,pin,"<script>Research</script>","localhost")
        with HTTPServer(("127.0.0.1",0),hub.make_handler(binary,lib,peer_registry=db)) as server:
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            try:
                opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                def page():
                    with opener.open(f"http://127.0.0.1:{server.server_port}/network",timeout=20) as r:return r.read().decode("utf-8")
                p=page()
                assert "&lt;script&gt;Research&lt;/script&gt;" in p and "<script>" not in p
                assert ident in p and pin in p and "Approved · localhost" in p
                run("peer-revoke",db,ident)
                assert "Revoked · localhost" in page()
            finally:server.shutdown();t.join(timeout=5)
    print("Peer registry HTTP smoke test passed")
if __name__=="__main__":main(sys.argv[1])
