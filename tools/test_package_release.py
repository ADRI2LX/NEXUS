import hashlib
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
import zipfile
import package_release

class ReleasePackageTest(unittest.TestCase):
    def test_archives_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"src";out=root/"out";source.mkdir();out.mkdir()
            (source/"Nexus").write_bytes(b"launcher");(source/"Nexus.exe").write_bytes(b"windows")
            (source/"data").mkdir();(source/"data"/"lesson").write_text("test")
            for platform in ("windows","linux","macos"):
                r=package_release.package(source,out,"0.99.0",platform,"a"*40)
                archive=out/r["artifact"]
                self.assertEqual(r["sha256"],hashlib.sha256(archive.read_bytes()).hexdigest())
                self.assertEqual(r["bytes"],archive.stat().st_size)
                self.assertEqual(json.loads((out/(r["artifact"]+".json")).read_text()),r)
                self.assertFalse(r["signed"])
                if platform=="windows":
                    with zipfile.ZipFile(archive) as z:self.assertEqual(z.read("Nexus/data/lesson"),b"test")
                else:
                    with tarfile.open(archive) as t:self.assertEqual(t.extractfile("Nexus/data/lesson").read(),b"test")
                with self.assertRaises(FileExistsError):package_release.package(source,out,"0.99.0",platform,"a"*40)
    def test_escaping_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"src";out=root/"out";source.mkdir();out.mkdir()
            (source/"Nexus").write_bytes(b"launcher")
            try:(source/"escape").symlink_to(out,target_is_directory=True)
            except OSError:self.skipTest("symlink privilege unavailable")
            with self.assertRaises(ValueError):package_release.package(source,out,"0.99.0","linux","a"*40)
            self.assertEqual(list(out.iterdir()),[])
