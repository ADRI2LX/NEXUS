"""Real Rust/HTTP test with public, deterministic test-only author fixture."""
import sys
import json
import re
import tempfile
import threading
import urllib.request
import urllib.error
from urllib.parse import urlencode
from pathlib import Path
from http.server import HTTPServer
from workspace_vault import crypt
from private_library import Session
import hub

def run(binary):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);library=root/"library";vault=root/"private.nxl";key=root/"author.nxk"
        password=b"fixture vault password 123"
        key_password=b"fixture author password 123"
        # NEXKEY01, test-only seed [63;32], fixed salt/nonce; never a production key.
        key.touch(mode=0o600)
        key.write_bytes(bytes.fromhex("4e45584b45593031000102030405060708090a0b0c0d0e0f000102030405060708090a0b0c0d0e0f10111213141516176e5f8c773187a973711d38eaac8fa43adcee2a5fa22f3baea807ea121d51996b08f930e4328b39890d45cb38d6474a8e"))
        vault.touch(mode=0o600)
        vault.write_bytes(crypt(binary,password,b"NXLIB001"+bytes(4),True))
        session=Session(binary,vault,library,password,author_key=key,author_password=key_password)
        policy=root/"trust.json"
        policy.touch(mode=0o600)
        policy.write_text(json.dumps({"authors":{session.author:"trusted"}}),encoding="utf-8")
        try:
            with HTTPServer(("127.0.0.1",0),hub.make_handler(binary,library,signed_library_session=session,trust_policy=policy)) as server:
                worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
                origin=f"http://127.0.0.1:{server.server_port}"
                opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                def req(fields=None,site=None,path="/private-library"):
                    request=urllib.request.Request(origin+path,data=urlencode(fields).encode() if fields is not None else None,headers={"Origin":site or origin} if fields is not None else {})
                    try:
                        with opener.open(request,timeout=150) as response:return response.status,response.read().decode(),response.headers
                    except urllib.error.HTTPError as error:
                        with error:return error.code,error.read().decode(),error.headers
                try:
                    status,body,headers=req()
                    assert status==200 and "New signed document" in body and headers["Cache-Control"]=="no-store"
                    csrf=re.search(r'name="csrf" value="([0-9a-f]{64})"',body).group(1)
                    fields={"csrf":csrf,"action":"publish","title":"Private test","text":"Evidence: secret fixture <script>proof</script>\nStudy: trial A\nDistance: 1 km\nPeriod: 2026-01-01/2026-01-10\nMass: 1 ± 0.1 kg","parent":"","source":"","confirm":"yes"}
                    before=vault.read_bytes()
                    assert req(fields,site="https://evil.invalid")[0]==403
                    assert req(dict(fields,csrf="bad"))[0]==403
                    assert vault.read_bytes()==before
                    status,body,_=req(fields)
                    assert status==200 and "Signed revision published" in body
                    ident=re.search(r'name="id" value="([0-9a-f]{64})"',body).group(1)
                    updated=vault.read_bytes()
                    assert updated!=before and b"secret fixture" not in updated
                    status,body,_=req({"csrf":csrf,"action":"read","id":ident})
                    assert status==200 and "secret fixture &lt;script&gt;proof&lt;/script&gt;" in body and "<script>" not in body
                    assert req(fields)[0]==200 and vault.read_bytes()==updated
                    assert req(dict(fields,parent="a"*64))[0]==400 and vault.read_bytes()==updated
                    # Send a real browser-style multipart upload, including
                    # binary bytes and an untrusted filename.
                    boundary="NexusTestBoundary7391"
                    fields2={"csrf":csrf,"title":"Binary evidence","parent":ident,"confirm":"yes"}
                    payload=b"\x00\xff\x80\r\nprivate-binary-proof\x00"
                    raw=b"".join(("--"+boundary+"\r\nContent-Disposition: form-data; name=\""+k+"\"\r\n\r\n"+v+"\r\n").encode() for k,v in fields2.items())
                    raw+=("--"+boundary+"\r\nContent-Disposition: form-data; name=\"file\"; filename=\"test.html\"\r\nContent-Type: text/html\r\n\r\n").encode()+payload+("\r\n--"+boundary+"--\r\n").encode()
                    def upload(data):
                        request=urllib.request.Request(origin+"/private-library/upload",data=data,headers={"Origin":origin,"Content-Type":"multipart/form-data; boundary="+boundary})
                        with opener.open(request,timeout=150) as response:return response.read().decode()
                    body=upload(raw)
                    attachment=re.search(r'name="id" value="([0-9a-f]{64})"',body).group(1)
                    updated=vault.read_bytes()
                    assert payload not in updated
                    assert "Revision already exists" in upload(raw)
                    assert vault.read_bytes()==updated
                    request=urllib.request.Request(origin+"/private-library",data=urlencode({"csrf":csrf,"action":"download","id":attachment}).encode(),headers={"Origin":origin})
                    with opener.open(request,timeout=150) as response:
                        assert response.read()==payload
                        assert response.headers["Content-Type"]=="application/octet-stream"
                        assert response.headers["Content-Disposition"].endswith('.bin"')
                        assert response.headers["Cache-Control"]=="no-store"
                    assert req({"csrf":csrf,"action":"download","id":ident})[0]==400
                    status,body,_=req({"csrf":csrf,"action":"ask","question":"secret fixture"})
                    assert status==200 and "Private evidence assistant" in body and "secret fixture &lt;script&gt;" in body and "<script>" not in body
                    assert req({"csrf":csrf,"action":"ask","question":"secret fixture","local_model":"yes"})[0]==400
                    status,body,_=req({"csrf":csrf,"action":"provenance","id":attachment})
                    assert status==200 and "Verified revision provenance" in body and "Ancestors: 1" in body
                    assert "Trust trusted" in body and ident in body and "2 trusted" in body
                    policy.write_text(json.dumps({"authors":{session.author:"blocked"}}),encoding="utf-8")
                    status,body,_=req({"csrf":csrf,"action":"provenance","id":attachment})
                    assert status==200 and "Trust blocked" in body and "2 blocked" in body
                    status,body,_=req({"csrf":csrf,"action":"ask","question":"secret fixture"})
                    assert status==200 and "Insufficient evidence" in body and "secret fixture" not in body
                    status,body,_=req({"csrf":csrf,"action":"quote","id":ident,"quote":"secret fixture <script>proof</script>"})
                    assert status==200 and "Exact quotation found" in body and "&lt;script&gt;" in body and "<script>" not in body and "Trust blocked" in body
                    status,body,_=req({"csrf":csrf,"action":"quote","id":ident,"quote":"nonexistent quote"})
                    assert status==200 and "Exact quotation not found" in body
                    assert req({"csrf":csrf,"action":"quote","id":attachment,"quote":"binary"})[0]==400
                    status,body,_=req(dict(fields,text="Evidence: revised <script>text</script>\nStudy: trial A\nDistance: 1000 m\nPeriod: 2026-01-10/2026-01-20\nMass: 1050 +/- 50 g",parent=ident,source="source two"))
                    assert status==200 and "Signed revision published" in body
                    child=re.search(r'name="id" value="([0-9a-f]{64})"',body).group(1)
                    updated=vault.read_bytes()
                    status,body,_=req({"csrf":csrf,"action":"compare","before":ident,"after":child})
                    assert status==200 and "4 added lines" in body and "4 removed lines" in body and "Direct child" in body
                    assert "source two" in body and "&lt;script&gt;text&lt;/script&gt;" in body and "<script>" not in body
                    status,body,_=req({"csrf":csrf,"action":"compare","before":ident,"after":attachment})
                    assert status==200 and "attachment_metadata_only" in body
                    assert req({"csrf":csrf,"action":"compare","before":ident,"after":"0"*64})[0]==400
                    status,body,_=req({"csrf":csrf,"action":"compare_field","before":ident,"after":child,"label":"Evidence"})
                    assert status==200 and "Potential discrepancy" in body and "Line 1" in body and "&lt;script&gt;" in body and "<script>" not in body
                    status,body,_=req({"csrf":csrf,"action":"compare_field","before":ident,"after":ident,"label":"Evidence"})
                    assert status==200 and "Literal values agree" in body
                    status,body,_=req({"csrf":csrf,"action":"compare_field","before":ident,"after":child,"label":"Evidence","context_label":"Study"})
                    assert status==200 and "Potential discrepancy" in body and "Context status: matching" in body and "Study: trial A" in body
                    status,body,_=req({"csrf":csrf,"action":"compare_field","before":ident,"after":child,"label":"Evidence","context_label":"Date"})
                    assert status==200 and "declared context unavailable" in body
                    status,body,_=req({"csrf":csrf,"action":"compare_field","before":ident,"after":child,"label":"Distance","context_label":"Study"})
                    assert status==200 and "Exact normalized values agree" in body and "1000 m (length)" in body and "Distance: 1 km" in body
                    status,body,_=req({"csrf":csrf,"action":"compare_field","before":ident,"after":child,"label":"Distance","context_label":"Date"})
                    assert status==200 and "declared context unavailable" in body and "Exact normalized measurements" not in body
                    status,body,_=req({"csrf":csrf,"action":"compare_field","before":ident,"after":child,"label":"Period","context_label":"Study"})
                    assert status==200 and "Calendar intervals overlap but differ" in body and "Normalized calendar intervals" in body
                    status,body,_=req({"csrf":csrf,"action":"compare_field","before":ident,"after":child,"label":"Mass","context_label":"Study"})
                    assert status==200 and "Declared uncertainty intervals overlap" in body and "[900, 1100] g" in body and "[1000, 1100] g" in body
                    assert "not a statistical significance test" in body
                    status,body,_=req({"csrf":csrf,"action":"compare_field","before":ident,"after":child,"label":"Mass","context_label":"Period"})
                    assert status==200 and "declared contexts differ" in body and "Normalized declared uncertainty intervals" not in body
                    status,body,_=req({"csrf":csrf,"action":"compare_field","before":ident,"after":child,"label":"Distance","context_label":"Period"})
                    assert status==200 and "declared contexts differ" in body and "Exact normalized measurements" not in body
                    assert req({"csrf":csrf,"action":"compare_field","before":ident,"after":child,"label":"Evidence","context_label":"Evidence"})[0]==400
                    status,body,_=req({"csrf":csrf,"action":"compare_field","before":ident,"after":attachment,"label":"Evidence"})
                    assert status==200 and "Inconclusive" in body and "not_text" in body
                    assert vault.read_bytes()==updated
                    assert req({"csrf":csrf,"action":"lock"})[0]==200
                    assert req({"csrf":csrf,"action":"provenance","id":attachment})[0]==423
                    assert req({"csrf":csrf,"action":"compare","before":ident,"after":child})[0]==423
                    assert req({"csrf":csrf,"action":"compare_field","before":ident,"after":child,"label":"Evidence"})[0]==423
                    assert req({"csrf":csrf,"action":"ask","question":"secret fixture"})[0]==423
                    assert session.is_locked and not session._password and not session._key_password
                    assert req(fields)[0]==423 and vault.read_bytes()==updated
                    assert req(path="/private-library?query=secret")[0]==400
                    assert set(p.name for p in root.iterdir())=={"private.nxl","author.nxk","trust.json"}
                finally:
                    server.shutdown();worker.join(timeout=5)
        finally:session.close()
    print("Private signed library real HTTP/Rust publish, read, CSRF, no-overwrite, lock passed")
if __name__=="__main__":run(Path(sys.argv[1]).resolve(strict=True))
