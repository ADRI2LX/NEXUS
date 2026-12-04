import unittest
import tempfile
import json
from pathlib import Path
import translate
class TranslationTests(unittest.TestCase):
    def test_phrase_and_abstention(self):
        book={("fr","sw","merci"):"Asante"}
        self.assertEqual(translate.translate(book," MERCI ","fr","sw")["translation"],"Asante")
        self.assertIsNone(translate.translate(book,"unknown","fr","sw")["translation"])
        self.assertFalse(translate.translate(book,"merci","fr","sw")["verified"])
    def test_conflicts(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"book.json"
            a={"source":"fr","target":"en","text":"Merci","translation":"Thanks"}
            p.write_text(json.dumps([a,dict(a,translation="Different")]))
            with self.assertRaises(ValueError):translate.load(p)
if __name__=="__main__":unittest.main()
