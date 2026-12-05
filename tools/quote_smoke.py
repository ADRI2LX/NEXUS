"""Verify exact signed passages through the real CLI, assistant and HTTP API."""
import pathlib,subprocess,sys,tempfile,threading,urllib.request
from http.server import HTTPServer
import hub,sdk,assistant
def main(binary):
    binary=pathlib.Path(binary).resolve(strict=True)
    with tempfile.TemporaryDirectory() as name:
        root=pathlib.Path(name);lib=root/"library";key=root/"key";doc=root/"lesson.txt"
        def run(*args):return subprocess.run([str(binary),*map(str,args)],check=True,capture_output=True,encoding="utf-8",timeout=30).stdout.strip()
        text="Éducation\n  Maji et eau.\n<unsafe>"
        doc.write_bytes(text.encode("utf-8"))
        run("keygen",key);rid=run("publish",lib,key,"Science",doc)
        sources=assistant.answer(binary,lib,"education")["sources"]
        assert len(sources)==1 and sources[0]["revision_id"]==rid
        quote=sources[0]["excerpt"];offset=sources[0]["excerpt_byte_offset"]
        assert text.encode("utf-8")[offset:offset+len(quote.encode("utf-8"))].decode("utf-8")==quote
        with HTTPServer(("127.0.0.1",0),hub.make_handler(binary,lib)) as server:
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            try:
                client=sdk.Client(server.server_port)
                assert client.quote(rid,quote)["exact_match"]
                assert not client.quote(rid,"invented claim")["exact_match"]
                opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(f"http://127.0.0.1:{server.server_port}/assistant?q=education",timeout=30) as r:
                    page=r.read().decode("utf-8")
                    assert "Check quotation against source" in page and "&lt;unsafe&gt;" in page
                    assert "<unsafe>" not in page
            finally:server.shutdown();t.join(timeout=5)
    print("Signed quotation HTTP/SDK test passed")
if __name__=="__main__":main(sys.argv[1])
