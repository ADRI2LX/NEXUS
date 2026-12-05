"""Workspace format, privacy and process-interruption regression tests."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from ide_store import Store, APPLICATION_ID, SCHEMA_VERSION
import workspace_backup


class WorkspaceSafetyTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.library = self.root / "library"
        self.path = self.root / "workspace.db"
        self.store = Store(self.path, self.library)
        self.project = self.store.create_project("Science")
        self.key = self.store.save(self.project, "Title", "committed")

    def test_schema_markers_and_future_version_rejected(self):
        with self.store.connection() as db:
            self.assertEqual(db.execute("PRAGMA application_id").fetchone()[0], APPLICATION_ID)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            db.execute("PRAGMA user_version=999")
        with self.assertRaises(ValueError):
            Store(self.path, self.library)

    def test_unrelated_database_unchanged(self):
        other = self.root / "other.db"
        with closing(sqlite3.connect(other)) as db:
            db.execute("CREATE TABLE unrelated(value TEXT)")
            db.execute("INSERT INTO unrelated VALUES('keep')")
            db.commit()
        other.chmod(0o600)
        original = other.read_bytes()
        with self.assertRaises(ValueError):
            Store(other, self.library)
        self.assertEqual(other.read_bytes(), original)

    def test_unknown_trigger_rejected(self):
        with self.store.connection() as db:
            db.execute("CREATE TRIGGER unknown AFTER INSERT ON projects BEGIN SELECT 1; END")
        with self.assertRaises(ValueError):
            Store(self.path, self.library)

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_insecure_permissions_rejected(self):
        self.path.chmod(0o644)
        try:
            with self.assertRaises(PermissionError):
                Store(self.path, self.library)
            with self.assertRaises(PermissionError):
                self.store.read(self.key)
        finally:
            self.path.chmod(0o600)

    def test_missing_database_not_recreated(self):
        self.path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.store.read(self.key)
        self.assertFalse(self.path.exists())

    def test_symlink_sidecar_rejected(self):
        other = self.root / "other"
        other.write_bytes(b"keep")
        sidecar = Path(str(self.path) + "-journal")
        try:
            sidecar.symlink_to(other)
        except OSError:
            self.skipTest("symlink privilege unavailable")
        with self.assertRaises(ValueError):
            self.store.read(self.key)
        self.assertEqual(other.read_bytes(), b"keep")

    def test_abrupt_exit_rolls_back_uncommitted_change(self):
        code = """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.execute('PRAGMA synchronous=FULL')
db.execute('BEGIN IMMEDIATE')
db.execute("UPDATE documents SET body='uncommitted'")
os._exit(23)
"""
        result = subprocess.run([sys.executable, "-c", code, str(self.path)], timeout=30)
        self.assertEqual(result.returncode, 23)
        recovered = Store(self.path, self.library)
        self.assertEqual(recovered.read(self.key)["body"], "committed")
        self.assertEqual(recovered.revision(self.key, 1)["body"], "committed")

    def test_backup_rejects_unknown_format_version(self):
        target = self.root / "snapshot.db"
        workspace_backup.snapshot(self.path, target, self.library)
        with closing(sqlite3.connect(target)) as db:
            db.execute("PRAGMA application_id=123")
        with self.assertRaises(ValueError):
            workspace_backup.validate_snapshot(target, self.library)


    def test_reject_lookalike_schema_and_hidden_name(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE sqliteXunexpected(value TEXT)")
            db.commit()
        with self.assertRaises(ValueError):
            self.store.read(self.key)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("DROP TABLE sqliteXunexpected")
            db.execute("ALTER TABLE projects ADD COLUMN unrelated TEXT")
            db.commit()
        with self.assertRaises(ValueError):
            Store(self.path, self.library)

    def test_changed_scope_rejected_on_existing_store(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("UPDATE metadata SET value='different' WHERE key='library'")
            db.commit()
        with self.assertRaises(ValueError):
            self.store.read(self.key)

    def test_backup_rejects_future_history(self):
        target = self.root / "snapshot.db"
        workspace_backup.snapshot(self.path, target, self.library)
        with closing(sqlite3.connect(target)) as db:
            db.execute("""INSERT INTO document_history
                       SELECT document,version+10,title,body,updated,archived FROM document_history""")
            db.commit()
        with self.assertRaises(ValueError):
            workspace_backup.validate_snapshot(target, self.library)

    def test_backup_rejects_invalid_project_state(self):
        target = self.root / "snapshot.db"
        workspace_backup.snapshot(self.path, target, self.library)
        with closing(sqlite3.connect(target)) as db:
            db.execute("UPDATE projects SET archived=2")
            db.commit()
        with self.assertRaises(ValueError):
            workspace_backup.validate_snapshot(target, self.library)
