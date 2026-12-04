import unittest
import tempfile
from pathlib import Path
import media
try:from PIL import Image
except ImportError:Image=None
@unittest.skipIf(Image is None,"optional Pillow not installed")
class MediaTests(unittest.TestCase):
    def test_image_metadata(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"test.png"
            Image.new("RGB",(32,16)).save(p)
            r=media.inspect(p)
            self.assertEqual((r["width"],r["height"]),(32,16))
            self.assertIsNone(r["ocr_text"])
if __name__=="__main__":unittest.main()
