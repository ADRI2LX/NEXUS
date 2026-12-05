import json
from pathlib import Path
import tempfile
import unittest

import package_release
import verify_release


class VerifyReleaseTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.source = root / "src"
        self.out = root / "out"
        self.source.mkdir()
        self.out.mkdir()
        (self.source / "Nexus").write_bytes(b"launcher")
        (self.source / "Nexus.exe").write_bytes(b"windows")
        self.version = "0.99.0"
        self.commit = "a" * 40
        self.platform = "windows"
        self.record = package_release.package(self.source, self.out, self.version, self.platform, self.commit)
        self.archive = self.out / self.record["artifact"]
        self.evidence = self.out / (self.record["artifact"] + ".json")

    def verify(self):
        return verify_release.verify(self.out, self.version, self.platform, self.commit)

    def change(self, **fields):
        self.evidence.write_text(json.dumps(dict(self.record, **fields)), encoding="utf-8")

    def test_good_all_platforms(self):
        for platform in ("windows", "linux", "macos"):
            with self.subTest(platform=platform):
                if platform != "windows":
                    package_release.package(self.source, self.out, self.version, platform, self.commit)
                result = verify_release.verify(self.out, self.version, platform, self.commit)
                self.assertTrue(result["integrity_verified"])
                self.assertFalse(result["publisher_authenticated"])

    def test_same_size_corruption(self):
        data = self.archive.read_bytes()
        self.archive.write_bytes(bytes([data[0] ^ 1]) + data[1:])
        with self.assertRaises(ValueError):
            self.verify()

    def test_extra_and_missing_bytes(self):
        data = self.archive.read_bytes()
        for altered in (data + b"x", data[:-1]):
            with self.subTest(length=len(altered)):
                self.archive.write_bytes(altered)
                with self.assertRaises(ValueError):
                    self.verify()

    def test_wrong_build_and_bad_metadata(self):
        for fields in ({"commit": "b" * 40}, {"version": "1.0.0"}, {"platform": "linux"},
                       {"artifact": "../other.zip"}, {"signed": True}, {"signed": 0},
                       {"bytes": True}, {"bytes": -1}, {"sha256": "x" * 64}, {"extra": 1}):
            with self.subTest(fields=fields):
                self.change(**fields)
                with self.assertRaises(ValueError):
                    self.verify()

    def test_duplicate_and_oversized_evidence(self):
        for raw in ('{"signed":false,"signed":true}', " " * (verify_release.MAX_RECORD + 1)):
            self.evidence.write_text(raw, encoding="utf-8")
            with self.assertRaises(ValueError):
                self.verify()

    def test_missing_archive(self):
        self.archive.unlink()
        with self.assertRaises(OSError):
            self.verify()

    def test_archive_symlink(self):
        self.archive.unlink()
        try:
            self.archive.symlink_to(self.source / "Nexus")
        except OSError:
            self.skipTest("symlink privilege unavailable")
        with self.assertRaises(ValueError):
            self.verify()
