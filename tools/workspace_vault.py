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
import time
import threading

from ide_store import Store, Locked, schema_state, private_file, APPLICATION_ID, SCHEMA_VERSION, EXPECTED_SQL
from workspace_backup import MAX_BYTES, MAX_ENVELOPE, path_outside_library, regular, readonly, validate_connection


def prompt(confirm=False, label="Workspace vault passphrase: "):
    # Reject getpass's insecure non-terminal fallback.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        password = getpass.getpass(label).encode("utf-8")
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


def configure(db):
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA secure_delete=ON")
    if db.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        raise ValueError("foreign key enforcement unavailable")


def memory_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    configure(db)
    return db


def verify(db, scope):
    if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID or db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
        raise ValueError("vault requires current workspace format")
    return validate_connection(db, scope)


def load(db, binary, path, password, scope):
    private_file(path)
    regular(path, MAX_ENVELOPE)
    with path.open("rb") as stream:
        envelope = stream.read(MAX_ENVELOPE + 1)
    plain = crypt(binary, password, envelope, False)
    db.deserialize(plain)
    del plain
    configure(db)
    deadline = time.monotonic() + 60
    db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
    try:
        verify(db, scope)
    finally:
        db.set_progress_handler(None, 0)


class Vault(Store):
    """Same workspace methods as Store, with encrypted disk persistence."""
    def __init__(self, binary, path, library, password, idle_seconds=None):
        self.binary = Path(binary).resolve(strict=True)
        self.path = path_outside_library(path, library)
        self.scope = str(Path(library).resolve())
        if idle_seconds is not None and not 1 <= idle_seconds <= 3600:
            raise ValueError("invalid vault idle timeout")
        if not isinstance(password, (bytes, bytearray)) or not 12 <= len(password) <= 1024:
            raise ValueError("invalid vault passphrase")
        self._password = bytearray(password)
        self._mutex = threading.RLock()
        self._idle_seconds = idle_seconds
        self._deadline = None
        self._timer = None
        self._generation = 0
        self._closed = False
        try:
            with self.connection():
                pass
        except BaseException:
            self.close()
            raise

    def _arm(self):
        if self._idle_seconds is None or self._closed:
            return
        self._generation += 1
        generation = self._generation
        if self._timer is not None:
            self._timer.cancel()
        self._deadline = time.monotonic() + self._idle_seconds
        self._timer = threading.Timer(self._idle_seconds, self._expire, (generation,))
        self._timer.daemon = True
        self._timer.start()

    def _expire(self, generation):
        with self._mutex:
            if generation == self._generation and not self._closed:
                self.close()

    def close(self):
        """Lock irreversibly for this session; wait for any active transaction."""
        with self._mutex:
            self._closed = True
            self._generation += 1
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            self._deadline = None
            for i in range(len(self._password)):
                self._password[i] = 0
            self._password.clear()

    @property
    def is_locked(self):
        with self._mutex:
            if self._deadline is not None and time.monotonic() >= self._deadline:
                self.close()
            return self._closed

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
                    deadline = time.monotonic() + 60
                    def progress(status, remaining, total):
                        if time.monotonic() > deadline:
                            raise TimeoutError("vault migration deadline exceeded")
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
        with self._mutex:
            if self.is_locked:
                raise Locked("Vault locked; restart NEXUS from the terminal to unlock")
            # Treat an active transaction as activity. The timer cannot erase
            # credentials while encryption/publication is running.
            with locked(self.path), closing(memory_db()) as db:
                load(db, self.binary, self.path, self._password, self.scope)
                db.execute("BEGIN IMMEDIATE")
                try:
                    yield db
                    db.commit()
                    if db.total_changes:
                        verify(db, self.scope)
                        publish(self.path, crypt(self.binary, self._password, serialized(db), True), create=False)
                except BaseException:
                    db.rollback()
                    raise
            self._arm()


def rekey_copy(binary, source, target, library, old_password, new_password):
    """Re-encrypt into a new file; leave source and its old passphrase intact."""
    binary = Path(binary).resolve(strict=True)
    source = path_outside_library(source, library)
    target = path_outside_library(target, library)
    scope = str(Path(library).resolve())
    if source.resolve() == target.resolve() or os.path.lexists(target):
        raise FileExistsError("choose a new vault destination")
    if old_password == new_password:
        raise ValueError("new passphrase must differ")
    with locked(source), locked(target), closing(memory_db()) as db:
        if os.path.lexists(target):
            raise FileExistsError("vault already exists")
        load(db, binary, source, old_password, scope)
        plain = serialized(db)
        sealed = crypt(binary, new_password, plain, True)
        if crypt(binary, new_password, sealed, False) != plain:
            raise ValueError("new vault verification failed")
        publish(target, sealed, create=True)
    return {"created": str(target), "source_unchanged": True, "old_vault_still_valid": True}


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
