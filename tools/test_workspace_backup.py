from contextlib import closing
from pathlib import Path
import sqlite3
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ide_store import Store
import workspace_backup as wb


class WorkspaceBackupTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.library = self.root / "library"
        self.source = self.root / "ide.db"
        self.target = self.root / "restored.db"
        self.archive = self.root / "backup.nxb"
        self.binary = self.root / "engine"
        self.binary.touch()
        self.store = Store(self.source, self.library)
        self.project = self.store.create_project("Science")
        self.key = self.store.save(self.project, "First", "evidence")
        self.store.save(self.project, "Second", "preuve", self.key, 1)

    def test_committed_wal_snapshot_and_history(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            self.store.save(self.project, "Third", "最新", self.key, 2)
            counts = wb.snapshot(self.source, self.target, self.library)
        self.assertEqual(counts, {"projects": 1, "documents": 1, "revisions": 3})
        recovered = Store(self.target, self.library)
        self.assertEqual(recovered.read(self.key)["body"], "最新")
        self.assertEqual(recovered.revision(self.key, 1)["body"], "evidence")

    def test_no_overwrite_and_sidecars(self):
        self.target.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            wb.snapshot(self.source, self.target, self.library)
        self.assertEqual(self.target.read_bytes(), b"keep")
        self.target.unlink()
        Path(str(self.target) + "-wal").touch()
        with self.assertRaises(FileExistsError):
            wb.snapshot(self.source, self.target, self.library)

    def test_wrong_library_and_corruption(self):
        wb.snapshot(self.source, self.target, self.library)
        with self.assertRaises(ValueError):
            wb.validate_snapshot(self.target, self.root / "other")
        self.target.write_bytes(b"not sqlite")
        with self.assertRaises(sqlite3.Error):
            wb.validate_snapshot(self.target, self.library)

    def test_inconsistent_revision_rejected(self):
        wb.snapshot(self.source, self.target, self.library)
        with closing(sqlite3.connect(self.target)) as db:
            db.execute("UPDATE documents SET body='wrong'")
            db.commit()
        with self.assertRaises(ValueError):
            wb.validate_snapshot(self.target, self.library)

    def test_failed_encryption_does_not_publish(self):
        with patch.object(wb, "run_engine", side_effect=subprocess.CalledProcessError(1, "engine")):
            with self.assertRaises(subprocess.CalledProcessError):
                wb.backup(self.binary, self.source, self.archive, self.library)
        self.assertFalse(self.archive.exists())
        self.assertEqual(list(self.root.glob(".nexus-backup-*")), [])

    def test_failed_decryption_does_not_publish(self):
        self.archive.write_bytes(b"invalid")
        with patch.object(wb, "run_engine", side_effect=subprocess.CalledProcessError(1, "engine")):
            with self.assertRaises(subprocess.CalledProcessError):
                wb.restore(self.binary, self.archive, self.target, self.library)
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.root.glob(".nexus-restore-*")), [])

    def test_restore_validates_before_publish(self):
        # Mock only the process boundary; SQLite validation is real.
        self.archive.write_bytes(b"placeholder")
        def decrypt(binary, command, source, target):
            self.assertEqual(command, "decrypt-backup")
            target.write_bytes(b"not sqlite")
        with patch.object(wb, "run_engine", side_effect=decrypt):
            with self.assertRaises(sqlite3.Error):
                wb.restore(self.binary, self.archive, self.target, self.library)
        self.assertFalse(self.target.exists())

    def test_recovery_from_valid_snapshot(self):
        self.archive.write_bytes(b"placeholder")
        def decrypt(binary, command, source, target):
            self.assertEqual(command, "decrypt-backup")
            wb.snapshot(self.source, target, self.library)
        with patch.object(wb, "run_engine", side_effect=decrypt):
            result = wb.restore(self.binary, self.archive, self.target, self.library)
        self.assertEqual(result["revisions"], 2)
        self.assertEqual(Store(self.target, self.library).read(self.key)["body"], "preuve")
        with self.assertRaises(FileExistsError):
            wb.restore(self.binary, self.archive, self.target, self.library)


    def test_verify_only_does_not_restore(self):
        self.archive.write_bytes(b"placeholder")
        def decrypt(binary, command, source, target):
            self.assertEqual(command, "decrypt-backup")
            wb.snapshot(self.source, target, self.library)
        with patch.object(wb, "run_engine", side_effect=decrypt):
            result = wb.verify_backup(self.binary, self.archive, self.library)
        self.assertEqual(result, {"projects": 1, "documents": 1, "revisions": 2,
                                  "verified": True, "restored": False})
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.root.glob(".nexus-verify-*")), [])
        self.assertEqual(self.archive.read_bytes(), b"placeholder")

    def test_verify_failure_leaves_no_output(self):
        self.archive.write_bytes(b"invalid")
        with patch.object(wb, "run_engine", side_effect=subprocess.CalledProcessError(1, "engine")):
            with self.assertRaises(subprocess.CalledProcessError):
                wb.verify_backup(self.binary, self.archive, self.library)
        self.assertEqual(list(self.root.glob(".nexus-verify-*")), [])
        self.assertFalse(self.target.exists())


    def test_publish_uses_writable_handle_without_truncating(self):
        staged = self.root / "staged"
        staged.write_bytes(b"verified content")
        real_fsync = os.fsync
        def checked_fsync(fd):
            # Empty write must still be permitted by the descriptor access mode.
            os.write(fd, b"")
            real_fsync(fd)
        with patch.object(wb.os, "fsync", side_effect=checked_fsync):
            wb.publish(staged, self.archive)
        self.assertEqual(self.archive.read_bytes(), b"verified content")
        self.assertEqual(staged.read_bytes(), b"verified content")

    def test_fsync_error_does_not_publish(self):
        staged = self.root / "staged"
        staged.write_bytes(b"verified content")
        with patch.object(wb.os, "fsync", side_effect=OSError("sync failed")):
            with self.assertRaises(OSError):
                wb.publish(staged, self.archive)
        self.assertFalse(self.archive.exists())
        self.assertEqual(staged.read_bytes(), b"verified content")
