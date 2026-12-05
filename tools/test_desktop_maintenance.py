"""Desktop launcher dispatch tests; no browser, server or interactive passphrase."""
from contextlib import redirect_stdout, redirect_stderr
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("desktop_maintenance_launcher",
    Path(__file__).resolve().parents[1] / "desktop" / "launcher.py")
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


class DesktopMaintenanceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.binary = self.root / "engine"
        self.binary.touch()
        self.library = self.root / "library"
        self.archive = self.root / "backup.nxb"
        self.workspace = self.root / "workspace.db"

    def invoke(self, *args):
        argv = ["Nexus", "--binary", str(self.binary), "--library", str(self.library), *args]
        with patch.object(launcher.sys, "argv", argv), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            launcher.main()

    def test_verify_dispatch_no_server(self):
        with patch.object(launcher, "HTTPServer") as server, \
             patch.object(launcher.webbrowser, "open") as browser, \
             patch.object(launcher.workspace_backup, "verify_backup", return_value={"verified": True}) as verify:
            self.invoke("--workspace-backup", "verify", "--backup-file", str(self.archive))
            verify.assert_called_once_with(self.binary.resolve(), self.archive, self.library)
            server.assert_not_called()
            browser.assert_not_called()

    def test_create_restore_dispatch(self):
        for action, function in (("create", "backup"), ("restore", "restore")):
            with self.subTest(action=action), patch.object(launcher, "HTTPServer") as server, \
                 patch.object(launcher.workspace_backup, function, return_value={}) as call:
                self.invoke("--workspace-backup", action, "--backup-file", str(self.archive),
                            "--workspace-db", str(self.workspace))
                expected = (self.workspace, self.archive) if action == "create" else (self.archive, self.workspace)
                call.assert_called_once_with(self.binary.resolve(), *expected, self.library)
                server.assert_not_called()

    def test_invalid_combinations(self):
        cases = [
            ["--workspace-backup", "verify"],
            ["--backup-file", str(self.archive)],
            ["--workspace-backup", "restore", "--backup-file", str(self.archive)],
            ["--workspace-backup", "verify", "--backup-file", str(self.archive), "--workspace-db", str(self.workspace)],
            ["--self-test", "--workspace-backup", "verify", "--backup-file", str(self.archive)],
        ]
        for args in cases:
            with self.subTest(args=args), patch.object(launcher, "HTTPServer") as server:
                with self.assertRaises(SystemExit) as exc:
                    self.invoke(*args)
                self.assertEqual(exc.exception.code, 2)
                server.assert_not_called()
