import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import publishing
class PublishingTests(unittest.TestCase):
    def test_form_validation(self):
        self.assertEqual(publishing.parse(b"title=A&text=Hello")["text"],"Hello")
        for raw in (b"title=A&title=B",b"path=secret",b"x="+b"a"*publishing.MAX_BODY):
            with self.assertRaises(ValueError):publishing.parse(raw)
    def test_key_and_reserved_source(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            lib=root/"lib";lib.mkdir()
            key=root/"key";key.write_bytes(b"x"*32)
            with patch.object(publishing.subprocess,"run") as run:
                with self.assertRaises(ValueError):publishing.publish("bin",lib,key,{"title":"A","text":"B","source":"urn:nexus:attachment:chunks-v1"})
                run.assert_not_called()
            inside=lib/"key";inside.write_bytes(b"x"*32)
            with self.assertRaises(ValueError):publishing.key_path(inside,lib)
if __name__=="__main__":unittest.main()
