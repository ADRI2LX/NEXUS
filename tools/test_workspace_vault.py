"""Real SQLite persistence tests with a mock cryptographic process boundary."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from ide_store import Store
import workspace_vault as vault


class VaultTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.binary = self.root / "engine"
        self.binary.touch()
        self.path = self.root / "workspace.nxv"
        self.library = self.root / "library"
        self.password = b"test password only"
        # Reversible fake transport, NOT encryption. Real Rust tested separately.
        def fake(binary, password, data, encrypt):
            if encrypt:
                return b"mock:" + data
            if not data.startswith(b"mock:"):
                raise ValueError("authentication failed")
            return data[5:]
        p = patch.object(vault, "crypt", side_effect=fake)
        p.start()
        self.addCleanup(p.stop)

    def create(self, source=None):
        return vault.Vault.create(self.binary, self.path, self.library, self.password, source)

    def test_create_save_reopen_history(self):
        store = self.create()
        project = store.create_project("Science")
        key = store.save(project, "First", "proof")
        store.save(project, "Second", "evidence", key, 1)
        reopened = vault.Vault(self.binary, self.path, self.library, self.password)
        self.assertEqual(reopened.read(key)["body"], "evidence")
        self.assertEqual(reopened.revision(key, 1)["body"], "proof")
        self.assertEqual(set(p.name for p in self.root.iterdir()), {"engine", "workspace.nxv"})

    def test_migration_keeps_original(self):
        source = self.root / "source.db"
        store = Store(source, self.library)
        key = store.save(store.create_project("Science"), "Title", "original")
        original = source.read_bytes()
        target = self.create(source)
        self.assertEqual(target.read(key)["body"], "original")
        self.assertEqual(source.read_bytes(), original)

    def test_failed_save_keeps_previous_ciphertext(self):
        store = self.create()
        project = store.create_project("Science")
        original = self.path.read_bytes()
        with patch.object(vault, "publish", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                store.save(project, "Title", "not saved")
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(store.documents(project), [])

    def test_no_overwrite_and_lock(self):
        store = self.create()
        original = self.path.read_bytes()
        with self.assertRaises(FileExistsError):
            self.create()
        with vault.locked(self.path):
            with self.assertRaises(FileExistsError):
                store.projects()
        self.assertEqual(self.path.read_bytes(), original)

    def test_wrong_library_and_damaged_envelope(self):
        self.create()
        with self.assertRaises(ValueError):
            vault.Vault(self.binary, self.path, self.root / "other", self.password)
        self.path.write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            vault.Vault(self.binary, self.path, self.library, self.password)


    def test_rekey_copy_and_no_overwrite(self):
        store = self.create()
        project = store.create_project("Science")
        key = store.save(project, "Title", "evidence")
        original = self.path.read_bytes()
        target = self.root / "new.nxv"
        result = vault.rekey_copy(self.binary, self.path, target, self.library, self.password, b"different passphrase")
        self.assertTrue(result["old_vault_still_valid"])
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(vault.Vault(self.binary, target, self.library, b"different passphrase").read(key)["body"], "evidence")
        with self.assertRaises(FileExistsError):
            vault.rekey_copy(self.binary, self.path, target, self.library, self.password, b"different passphrase")

    def test_rekey_failure_leaves_no_destination(self):
        self.create()
        original = self.path.read_bytes()
        target = self.root / "new.nxv"
        with patch.object(vault, "publish", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                vault.rekey_copy(self.binary, self.path, target, self.library, self.password, b"different passphrase")
        self.assertFalse(target.exists())
        self.assertEqual(self.path.read_bytes(), original)

    def test_vault_rejects_invalid_record(self):
        store = self.create()
        project = store.create_project("Science")
        original = self.path.read_bytes()
        with self.assertRaises(ValueError):
            with store.connection() as db:
                db.execute("UPDATE projects SET archived=2 WHERE id=?", (project,))
        self.assertEqual(self.path.read_bytes(), original)


    def test_explicit_lock_is_irreversible_for_session(self):
        from ide_store import Locked
        store = self.create()
        project = store.create_project("Science")
        original = self.path.read_bytes()
        store.close()
        self.assertTrue(store.is_locked)
        self.assertEqual(store._password, bytearray())
        with self.assertRaises(Locked):
            store.save(project, "Title", "rejected")
        self.assertEqual(self.path.read_bytes(), original)
        store.close()
        self.assertEqual(len(vault.Vault(self.binary, self.path, self.library, self.password).projects()), 1)

    def test_idle_expiry_and_stale_timer(self):
        from ide_store import Locked
        self.create()
        # Exercise generation checks deterministically, without wall-clock sleeps.
        store = vault.Vault(self.binary, self.path, self.library, self.password, idle_seconds=300)
        self.addCleanup(store.close)
        generation = store._generation
        store.projects()
        self.assertGreater(store._generation, generation)
        store._expire(generation)
        self.assertFalse(store.is_locked)
        store._expire(store._generation)
        self.assertTrue(store.is_locked)
        with self.assertRaises(Locked):
            store.projects()

    def test_overdue_access_rejected_even_without_timer_callback(self):
        from ide_store import Locked
        self.create()
        store = vault.Vault(self.binary, self.path, self.library, self.password, idle_seconds=300)
        self.addCleanup(store.close)
        with patch.object(vault.time, "monotonic", return_value=store._deadline + 1):
            with self.assertRaises(Locked):
                store.projects()
        self.assertTrue(store.is_locked)


    def test_repeated_locked_checks_do_not_rearm_or_reclose(self):
        store = self.create()
        store.close()
        generation = store._generation
        self.assertTrue(store.is_locked)
        self.assertTrue(store.is_locked)
        self.assertEqual(store._generation, generation)
        self.assertIsNone(store._deadline)

    def test_invalid_passphrase_rejected_before_read(self):
        self.create()
        with patch.object(vault, "load") as load:
            with self.assertRaises(ValueError):
                vault.Vault(self.binary, self.path, self.library, b"short")
            load.assert_not_called()
