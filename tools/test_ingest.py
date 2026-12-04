import tempfile
import unittest
from pathlib import Path
import zipfile
import ingest
class IngestTests(unittest.TestCase):
    def test_html_no_scripts(self):
        self.assertEqual(ingest.html_text(b"<h1>Science</h1><script>evil()</script><p>Water &amp; air</p>"),"Science\nWater & air")
    def test_epub_and_limit(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"lesson.epub"
            with zipfile.ZipFile(p,"w") as z:z.writestr("chapter.xhtml","<p>Water</p>")
            self.assertEqual(ingest.extract(p),"Water")
            p=Path(root)/"bad.html"
            p.write_text("<script>only</script>")
            with self.assertRaises(ValueError):ingest.extract(p)
if __name__=="__main__":unittest.main()
