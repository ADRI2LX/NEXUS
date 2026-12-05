"""Encrypted, consistent workspace snapshots and no-overwrite recovery.

Use trusted local directories and an independently trusted NEXUS engine.
The live SQLite database remains plaintext; temporary snapshots are plaintext
inside a private directory. This is not full-library or filesystem encryption.
"""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import tempfile
import time
from ide_store import schema_state, private_file

MAX_BYTES = 64 * 1024 * 1024
MAX_ENVELOPE = MAX_BYTES + 64
TIMEOUT = 60
TABLES = {"metadata", "projects", "documents", "document_history"}


def regular(path, limit):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
        raise ValueError("invalid or oversized regular input file")


def path_outside_library(path, library):
    path = Path(path).absolute()
    if path.is_symlink() or path.resolve().is_relative_to(Path(library).resolve()):
        raise ValueError("workspace and backup files must be outside the signed library")
    return path


def vacant(path, *, sqlite_target=False):
    names = [path]
    if sqlite_target:
        names.extend(Path(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal"))
    if any(os.path.lexists(name) for name in names):
        raise FileExistsError("destination or SQLite sidecar already exists")


def readonly(path):
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    return db


def validate_snapshot(path, library):
    regular(path, MAX_BYTES)
    # A portable snapshot must be standalone, not depend on an external WAL.
    for suffix in ("-wal", "-shm", "-journal"):
        if os.path.lexists(str(path) + suffix):
            raise ValueError("unexpected snapshot sidecar")
    deadline = time.monotonic() + TIMEOUT
    with closing(readonly(path)) as db:
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        schema_state(db)
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("workspace integrity check failed")
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("workspace foreign key check failed")
        scope = db.execute("SELECT value FROM metadata WHERE key='library'").fetchall()
        if scope != [(str(Path(library).resolve()),)]:
            raise ValueError("workspace belongs to a different library")
        if db.execute("""SELECT 1 FROM documents d LEFT JOIN document_history h
                        ON d.id=h.document AND d.version=h.version
                        WHERE h.document IS NULL OR d.title IS NOT h.title
                           OR d.body IS NOT h.body OR d.archived IS NOT h.archived
                        LIMIT 1""").fetchone() is not None:
            raise ValueError("current workspace revision is inconsistent")
        return {"projects": db.execute("SELECT count(*) FROM projects").fetchone()[0],
                "documents": db.execute("SELECT count(*) FROM documents").fetchone()[0],
                "revisions": db.execute("SELECT count(*) FROM document_history").fetchone()[0]}


def snapshot(source, target, library):
    source = Path(source).absolute()
    target = Path(target).absolute()
    regular(source, MAX_BYTES)
    private_file(source)
    for suffix in ("-wal", "-shm", "-journal"):
        private_file(Path(str(source) + suffix), optional=True)
    vacant(target, sqlite_target=True)
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    deadline = time.monotonic() + TIMEOUT
    # Online backup API captures committed data, including committed WAL pages.
    # The caller supplies a private staging directory.
    with closing(readonly(source)) as src, closing(sqlite3.connect(target, timeout=5)) as dst:
        page_size = src.execute("PRAGMA page_size").fetchone()[0]

        def progress(status, remaining, total):
            if total * page_size > MAX_BYTES:
                raise ValueError("snapshot exceeds encrypted backup size limit")
            if time.monotonic() > deadline:
                raise TimeoutError("workspace snapshot deadline exceeded")

        src.backup(dst, pages=64, progress=progress, sleep=0.05)
        if dst.execute("PRAGMA journal_mode=DELETE").fetchone()[0].lower() != "delete":
            raise ValueError("cannot finalize standalone snapshot")
    return validate_snapshot(target, library)


def publish(source, target, *, sqlite_target=False):
    vacant(target, sqlite_target=sqlite_target)
    # Windows FlushFileBuffers/_commit requires a writable file handle.
    # The staging file is private and already validated; do not truncate it.
    with source.open("r+b") as stream:
        os.fsync(stream.fileno())
    # No replacement, including in a race for the final destination filename.
    # Both files are on the same filesystem. Never fall back to unsafe copying.
    os.link(source, target)


def run_engine(binary, command, source, target):
    # Rust prompts on the terminal. No passphrase in arguments, env or logs.
    subprocess.run([str(binary), command, str(source), str(target)], check=True, timeout=300)


def backup(binary, workspace, archive, library):
    binary = Path(binary).resolve(strict=True)
    workspace = path_outside_library(workspace, library)
    archive = path_outside_library(archive, library)
    vacant(archive)
    with tempfile.TemporaryDirectory(dir=archive.parent, prefix=".nexus-backup-") as tmp:
        plain = Path(tmp) / "workspace.db"
        sealed = Path(tmp) / "workspace.nxb"
        counts = snapshot(workspace, plain, library)
        run_engine(binary, "encrypt-backup", plain, sealed)
        regular(sealed, MAX_ENVELOPE)
        publish(sealed, archive)
    return dict(counts, encrypted=True, backup=str(archive))


def restore(binary, archive, workspace, library):
    binary = Path(binary).resolve(strict=True)
    archive = path_outside_library(archive, library)
    workspace = path_outside_library(workspace, library)
    vacant(workspace, sqlite_target=True)
    regular(archive, MAX_ENVELOPE)
    with tempfile.TemporaryDirectory(dir=workspace.parent, prefix=".nexus-restore-") as tmp:
        plain = Path(tmp) / "workspace.db"
        run_engine(binary, "decrypt-backup", archive, plain)
        counts = validate_snapshot(plain, library)
        if os.name != "nt":
            plain.chmod(0o600)
        publish(plain, workspace, sqlite_target=True)
    return dict(counts, restored=str(workspace), encrypted_at_rest=False)


def verify_backup(binary, archive, library):
    """Authenticate and validate a backup without publishing a recovered database."""
    binary = Path(binary).resolve(strict=True)
    archive = path_outside_library(archive, library)
    regular(archive, MAX_ENVELOPE)
    with tempfile.TemporaryDirectory(dir=archive.parent, prefix=".nexus-verify-") as tmp:
        plain = Path(tmp) / "workspace.db"
        run_engine(binary, "decrypt-backup", archive, plain)
        counts = validate_snapshot(plain, library)
    return dict(counts, verified=True, restored=False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=("create", "restore", "verify"))
    p.add_argument("--binary", required=True)
    p.add_argument("--library", required=True)
    p.add_argument("--workspace-db")
    p.add_argument("--backup", required=True)
    args = p.parse_args()
    if args.operation != "verify" and not args.workspace_db:
        p.error("--workspace-db is required for create or restore")
    if args.operation == "verify" and args.workspace_db:
        p.error("verify does not accept a workspace destination")
    try:
        if args.operation == "create":
            result = backup(args.binary, args.workspace_db, args.backup, args.library)
        elif args.operation == "restore":
            result = restore(args.binary, args.backup, args.workspace_db, args.library)
        else:
            result = verify_backup(args.binary, args.backup, args.library)
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as error:
        p.exit(1, f"Workspace backup/recovery failed: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
