import tempfile
import os
import json
import unittest
from pathlib import Path
from unittest.mock import patch
import security_center
from ide_store import Store
from workspace_vault import Vault


class SecurityCenterTests(unittest.TestCase):
    def test_disabled_is_not_secure_by_default(self):
        report = security_center.status(None)
        self.assertEqual(report["workspace"]["mode"], "disabled")
        self.assertFalse(report["production_certified"])
        self.assertFalse(report["signed_library"]["application_encryption"])
        self.assertEqual(report["backup"]["verification"], "not_performed")
        page = security_center.view(report, "fixture")
        self.assertIn("Not enabled", page)
        self.assertNotIn("Lock private workspace</button>", page)

    def test_plaintext_reports_actual_mode_without_document_reads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = Store(root / "private.db", root / "library")
            project = store.create_project("Private project marker")
            store.save(project, "Private title marker", "Private body marker")
            with patch.object(store, "connection", side_effect=AssertionError("unexpected storage read")):
                report = security_center.status(store, publishing=True, trust_policy=True, trusted_only=True, peers=True)
                page = security_center.view(report, "fixture")
            self.assertIn("Standard SQLite", page)
            self.assertIn("Raw key enabled", page)
            self.assertIn("Policy configured", page)
            self.assertNotIn("Private project marker", page)
            self.assertNotIn("Private body marker", page)
            self.assertNotIn(str(root), page)

    def test_encrypted_unlocked_and_locked_without_crypto_or_idle_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root / "engine"
            binary.touch()
            def crypt(binary, password, payload, encrypt):
                return b"fixture:" + payload if encrypt else payload[8:]
            with patch("workspace_vault.crypt", side_effect=crypt):
                created = Vault.create(binary, root / "vault.nxv", root / "library", b"fixture passphrase")
                created.close()
                vault = Vault(binary, root / "vault.nxv", root / "library", b"fixture passphrase", idle_seconds=300)
            self.addCleanup(vault.close)
            deadline = vault._deadline
            with patch.object(vault, "connection", side_effect=AssertionError("unexpected vault read")):
                report = security_center.status(vault)
                self.assertEqual(report["workspace"], {"mode": "encrypted", "session": "unlocked"})
                self.assertIn("Lock private workspace</button>", security_center.view(report, "fixture"))
                self.assertEqual(vault._deadline, deadline)
                vault.close()
                report = security_center.status(vault)
                self.assertEqual(report["workspace"]["session"], "locked")
                self.assertNotIn("Lock private workspace</button>", security_center.view(report, "fixture"))


    def test_metadata_missing_size_and_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "private-key"
            self.assertEqual(security_center.file_status(path), "missing")
            self.assertEqual(security_center.file_status(Path(tmp)), "not_regular")
            path.write_bytes(b"x")
            self.assertEqual(security_center.file_status(path, expected_size=32), "unexpected_size")
            path.write_bytes(b"x"*32)
            if os.name == "posix":
                path.chmod(0o600)
                self.assertEqual(security_center.file_status(path), "private_posix")
                path.chmod(0o644)
                self.assertEqual(security_center.file_status(path), "permissions_warning")
                link = Path(tmp) / "link"
                link.symlink_to(path)
                self.assertEqual(security_center.file_status(link), "not_regular")
            else:
                self.assertEqual(security_center.file_status(path), "acl_not_checked")

    def test_report_redacts_paths_and_key_material(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = Path(tmp) / "secret-path-marker"
            key.write_bytes(b"secret-key-material-marker-12345")
            with patch.object(Path, "open", side_effect=AssertionError("unexpected file read")):
                report = security_center.status(None, publishing=True, signing_key=key)
            encoded = json.dumps(report)
            self.assertEqual(report["schema"], 2)
            self.assertNotIn("secret-path-marker", encoded)
            self.assertNotIn("secret-key-material-marker", encoded)
            self.assertNotIn(str(tmp), encoded)
            self.assertFalse(report["production_certified"])
