"""End-to-end smoke test with the real compiled NEXUS Rust engine, no mocks."""
import sys
from pathlib import Path
import tempfile

from ide_store import Store
from workspace_vault import Vault, rekey_copy


def rejected(call):
    try:
        call()
    except ValueError:
        return
    raise AssertionError("invalid vault accepted")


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
        assert set(p.name for p in root.iterdir()) == {"original.db", "private.nxv", "damaged.nxv", "rotated.nxv"}
    print("Real Rust vault smoke passed: migration, edit, history, wrong password, tampering, rekey")


if __name__ == "__main__":
    run(sys.argv[1])
