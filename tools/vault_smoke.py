"""End-to-end smoke test with the real compiled NEXUS Rust engine, no mocks."""
import sys
import json
from pathlib import Path
import tempfile
import re
import threading
import urllib.request
import urllib.error
from urllib.parse import urlencode
from http.server import HTTPServer
from assistant import NoRedirect
import hub

from ide_store import Store
from workspace_vault import Vault, rekey_copy


def rejected(call):
    try:
        call()
    except ValueError:
        return
    raise AssertionError("invalid vault accepted")


def http_lock(binary, library, store, key, marker):
    """Actual HTTP routes, real Rust vault, no browser or crypto mocks."""
    with HTTPServer(("127.0.0.1", 0), hub.make_handler(binary, library, workspace_store=store)) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        origin = f"http://127.0.0.1:{server.server_port}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        def request(path, fields=None, site=None, cross_site=False):
            req = urllib.request.Request(origin + path,
                data=urlencode(fields).encode() if fields is not None else None,
                headers=({"Origin": site or origin} if fields is not None else {}) | ({"Sec-Fetch-Site":"cross-site"} if cross_site else {}))
            try:
                with opener.open(req, timeout=60) as response:
                    return response.status, response.read().decode("utf-8"), response.headers
            except urllib.error.HTTPError as error:
                with error:
                    return error.code, error.read().decode("utf-8"), error.headers
        try:
            location = "/ide/edit?id=" + key
            status, body, headers = request(location)
            assert status == 200 and marker in body and "Lock private workspace" in body
            assert headers["Cache-Control"] == "no-store"
            token = re.search(r'name="csrf" value="([0-9a-f]{64})"', body).group(1)
            fields = {"csrf": token, "action": "lock-vault"}
            assert request("/ide", fields, "https://evil.invalid")[0] == 403
            assert request("/ide", dict(fields, csrf="wrong"))[0] == 403
            assert not store.is_locked
            before = store.path.read_bytes()
            deadline = store._deadline
            status, body, headers = request("/security")
            assert status == 200 and "Encrypted vault" in body and "Session: unlocked." in body
            assert marker not in body and str(store.path) not in body
            assert headers["Cache-Control"] == "no-store"
            assert store._deadline == deadline
            assert headers["Referrer-Policy"] == "same-origin"
            status, raw, headers = request("/api/v1/security")
            report = json.loads(raw)
            assert status == 200 and report["workspace"]["session"] == "unlocked"
            assert headers["Cache-Control"] == "no-store"
            assert token not in raw and marker not in raw and str(store.path) not in raw
            assert request("/api/v1/security?x=1")[0] == 400
            assert request("/api/v1/security",cross_site=True)[0] == 403
            assert request("/security",cross_site=True)[0] == 403
            assert store._deadline == deadline
            assert request("/ide", fields)[0] == 303
            assert store.is_locked
            status, body, headers = request("/security")
            assert status == 200 and "Session: locked." in body and "Lock private workspace</button>" not in body
            assert marker not in body and str(store.path) not in body
            status, raw, _ = request("/api/v1/security")
            assert status == 200 and json.loads(raw)["workspace"]["session"] == "locked"
            assert token not in raw and marker not in raw
            for path in ("/ide", location, "/ide/history?id=" + key + "&previous=1"):
                status, body, headers = request(path)
                assert status == 423 and marker not in body
                assert headers["Cache-Control"] == "no-store"
            submitted = "unsaved <script>fixture</script>"
            status, body, headers = request("/ide", {
                "csrf": token, "action": "save", "project": "a"*32, "id": key,
                "version": "2", "title": "Unsaved title", "body": submitted})
            assert status == 423 and "not saved" in body and "Unsaved title" in body
            assert "unsaved &lt;script&gt;fixture&lt;/script&gt;" in body
            assert "<script>fixture</script>" not in body and marker not in body
            assert headers["Cache-Control"] == "no-store"
            assert store.path.read_bytes() == before
        finally:
            server.shutdown()
            worker.join(timeout=5)
            store.close()


def run(binary):
    binary = Path(binary).resolve(strict=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        library = root / "library"
        original = root / "original.db"
        encrypted = root / "private.nxv"
        rotated = root / "rotated.nxv"
        password = b"fixture vault password 123"
        new = b"fixture changed password 456"
        marker = "private-knowledge-fixture-739185"
        source = Store(original, library)
        key = source.save(source.create_project("Science"), "First", marker)
        original_bytes = original.read_bytes()
        store = Vault.create(binary, encrypted, library, password, source=original)
        store.save(source.read(key)["project"], "Updated", marker + "-updated", key, 1)
        assert original.read_bytes() == original_bytes
        data = encrypted.read_bytes()
        assert data.startswith(b"NEXBAK01") and marker.encode() not in data
        assert Vault(binary, encrypted, library, password).revision(key, 1)["body"] == marker
        rejected(lambda: Vault(binary, encrypted, library, b"incorrect password"))
        damaged = root / "damaged.nxv"
        damaged.touch(mode=0o600)
        damaged.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        rejected(lambda: Vault(binary, damaged, library, password))
        rekey_copy(binary, encrypted, rotated, library, password, new)
        assert encrypted.read_bytes() == data
        rejected(lambda: Vault(binary, rotated, library, password))
        assert Vault(binary, rotated, library, new).read(key)["body"] == marker + "-updated"
        http_lock(binary, library, Vault(binary, rotated, library, new, idle_seconds=300), key, marker)
        assert set(p.name for p in root.iterdir()) == {"original.db", "private.nxv", "damaged.nxv", "rotated.nxv"}
    print("Real Rust vault smoke passed: migration, edit, history, wrong password, tampering, rekey, HTTP lock and rejected save")


if __name__ == "__main__":
    run(sys.argv[1])
