"""Experimental encrypted-at-rest workspace, using the existing Rust AEAD.

One process/transaction at a time, whole database snapshots up to 64 MiB.
No plaintext database files created by this mode. Trusted local filesystem only.
"""
from contextlib import contextmanager, closing
import getpass
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import warnings

from ide_store import Store, schema_state, private_file, APPLICATION_ID, SCHEMA_VERSION, EXPECTED_SQL
from workspace_backup import MAX_BYTES, MAX_ENVELOPE, path_outside_library, regular, readonly


def prompt(confirm=False):
    # Reject getpass's insecure non-terminal fallback.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        password = getpass.getpass("Workspace vault passphrase: ").encode("utf-8")
        if confirm and password != getpass.getpass("Confirm passphrase: ").encode("utf-8"):
            raise ValueError("passphrases differ")
    if not 12 <= len(password) <= 1024:
        raise ValueError("passphrase must contain 12–1024 UTF-8 bytes")
    return password


def crypt(binary, password, payload, encrypt):
    limit = MAX_BYTES if encrypt else MAX_ENVELOPE
    if not 12 <= len(password) <= 1024 or not 0 < len(payload) <= limit:
        raise ValueError("invalid vault input")
    frame = len(password).to_bytes(4, "big") + password + payload
    command = "seal-workspace-pipe" if encrypt else "open-workspace-pipe"
    result = subprocess.run([str(binary), command], input=frame, capture_output=True, timeout=120)
    if result.returncode != 0:
        raise ValueError("vault encryption/authentication failed")
    limit = MAX_ENVELOPE if encrypt else MAX_BYTES
    if not 0 < len(result.stdout) <= limit:
        raise ValueError("invalid vault output")
    return result.stdout


@contextmanager
def locked(path):
    lock = Path(str(path) + ".lock")
    # No automatic stale-lock removal: operator must establish no process uses it.
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        os.close(fd)
        yield
    finally:
        lock.unlink()


def publish(path, ciphertext, *, create):
    fd, name = tempfile.mkstemp(prefix=".nexus-vault-", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(ciphertext)
            stream.flush()
            os.fsync(stream.fileno())
        if create:
            os.link(temp, path)
        else:
            os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def memory_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA secure_delete=ON")
    return db


def verify(db, scope):
    schema_state(db)
    if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID or db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
        raise ValueError("vault requires current workspace format")
    if [tuple(r) for r in db.execute("SELECT value FROM metadata WHERE key='library'")] != [(scope,)]:
        raise ValueError("vault belongs to a different library")
    if [tuple(r) for r in db.execute("PRAGMA quick_check")] != [("ok",)]:
        raise ValueError("workspace integrity check failed")
    if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("workspace foreign key check failed")
    if db.execute("""SELECT 1 FROM documents d LEFT JOIN document_history h
                     ON d.id=h.document AND d.version=h.version
                     WHERE h.document IS NULL OR d.title IS NOT h.title
                     OR d.body IS NOT h.body OR d.archived IS NOT h.archived LIMIT 1""").fetchone():
        raise ValueError("workspace revision mismatch")


class Vault(Store):
    """Same workspace methods as Store, with encrypted disk persistence."""
    def __init__(self, binary, path, library, password):
        self.binary = Path(binary).resolve(strict=True)
        self.path = path_outside_library(path, library)
        self.scope = str(Path(library).resolve())
        self.password = password
        with self.connection():
            pass

    @classmethod
    def create(cls, binary, path, library, password, source=None):
        binary = Path(binary).resolve(strict=True)
        path = path_outside_library(path, library)
        scope = str(Path(library).resolve())
        with locked(path), closing(memory_db()) as db:
            if os.path.lexists(path):
                raise FileExistsError("vault already exists")
            if source is None:
                for sql in EXPECTED_SQL.values():
                    db.execute(sql)
                db.execute("INSERT INTO metadata VALUES('library',?)", (scope,))
                db.execute(f"PRAGMA application_id={APPLICATION_ID}")
                db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
                db.commit()
            else:
                source = path_outside_library(source, library)
                private_file(source)
                regular(source, MAX_BYTES)
                for suffix in ("-wal", "-shm", "-journal"):
                    private_file(Path(str(source)+suffix), optional=True)
                with closing(readonly(source)) as src:
                    size = src.execute("PRAGMA page_size").fetchone()[0]
                    def progress(status, remaining, total):
                        if total * size > MAX_BYTES:
                            raise ValueError("vault exceeds size limit")
                    src.backup(db, pages=64, progress=progress)
                # In-memory destination may inherit WAL header bytes. Normalize
                # the serialized SQLite header below, not a disk journal.
            verify(db, scope)
            plain = serialized(db)
            publish(path, crypt(binary, password, plain, True), create=True)
        return cls(binary, path, library, password)

    @contextmanager
    def connection(self):
        with locked(self.path), closing(memory_db()) as db:
            private_file(self.path)
            regular(self.path, MAX_ENVELOPE)
            with self.path.open("rb") as stream:
                envelope = stream.read(MAX_ENVELOPE + 1)
            plain = crypt(self.binary, self.password, envelope, False)
            db.deserialize(plain)
            del plain
            verify(db, self.scope)
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.commit()
                if db.total_changes:
                    verify(db, self.scope)
                    publish(self.path, crypt(self.binary, self.password, serialized(db), True), create=False)
            except BaseException:
                db.rollback()
                raise


def serialized(db):
    # sqlite3 backup of WAL DBs can retain WAL read/write flags in its header.
    # SQLite deserialize needs the standalone rollback-mode representation.
    data = db.serialize()
    if len(data) > MAX_BYTES or len(data) < 100 or not data.startswith(b"SQLite format 3\x00"):
        raise ValueError("invalid or oversized serialized workspace")
    if data[18:20] != b"\x01\x01":
        # Do not patch SQLite's format by hand; reject unsupported source.
        raise ValueError("vault requires a standalone rollback-mode SQLite snapshot")
    return data
