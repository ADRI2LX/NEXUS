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
        try:
            with HTTPServer(("127.0.0.1",0),hub.make_handler(binary,library,signed_library_session=session)) as server:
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
                    fields={"csrf":csrf,"action":"publish","title":"Private test","text":"secret fixture <script>proof</script>","parent":"","source":"","confirm":"yes"}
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
                    assert req({"csrf":csrf,"action":"lock"})[0]==200
                    assert session.is_locked and not session._password and not session._key_password
                    assert req(fields)[0]==423 and vault.read_bytes()==updated
                    assert req(path="/private-library?query=secret")[0]==400
                    assert set(p.name for p in root.iterdir())=={"private.nxl","author.nxk"}
                finally:
                    server.shutdown();worker.join(timeout=5)
        finally:session.close()
    print("Private signed library real HTTP/Rust publish, read, CSRF, no-overwrite, lock passed")
if __name__=="__main__":run(Path(sys.argv[1]).resolve(strict=True))
