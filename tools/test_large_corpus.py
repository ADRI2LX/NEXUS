import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from build_large_corpus import build,numeric,evidence,evidence_counts
from train_large_llm import read_dataset
import assistant
import workspace

ROOT=Path(__file__).resolve().parent.parent
class CurriculumTests(unittest.TestCase):
    def test_repeatable_and_disjoint(self):
        with TemporaryDirectory() as temp:
            root=Path(temp)
            a=build(ROOT/"examples/llm",root/"a")
            b=build(ROOT/"examples/llm",root/"b")
            self.assertEqual(a,b)
            seen=set()
            for split,count in (("train",12272),("validation",1206),("heldout",1800)):
                rows,keys,digest=read_dataset(root/"a"/f"{split}.jsonl")
                self.assertEqual(len(rows),count)
                self.assertFalse(seen&keys)
                self.assertEqual(digest,a["splits"][split]["sha256"])
                seen.update(keys)
            self.assertFalse(a["production_eligible"])
    def test_known_answers(self):
        self.assertEqual(json.loads(numeric("equation",100,0,"fr")["answer"])["result"],"109/311")
        self.assertEqual(json.loads(numeric("conversion",100,0,"en")["answer"])["result"],"311002")
        for status,n in (("answered",1),("insufficient",0),("conflict",2)):
            row=evidence("truth","train",100,0,"fr",status)
            label=json.loads(row["answer"])
            self.assertEqual(label["status"],status)
            self.assertEqual(len(label["sources"]),n)
    def test_expanded_families(self):
        expected={"fraction_add":"219/2","mean":"140","energy":"622","work":"622","area":"311","interest":"933/50"}
        # a=311, b=2, c=107
        expected["fraction_add"]="1147/6"
        for family,value in expected.items():
            for lang in ("fr","en"):
                self.assertEqual(json.loads(numeric(family,100,0,lang)["answer"])["result"],value)
        for lang in ("fr","en"):
            for status in ("answered","insufficient","conflict"):
                row=evidence_counts("verify","heldout",2020,2,lang,status)
                label=json.loads(row["answer"])
                self.assertEqual(label["status"],status)
                self.assertEqual(label["answer"],"6067" if status=="answered" else None)
                self.assertEqual(len(label["sources"]),{"answered":1,"insufficient":0,"conflict":2}[status])
    def test_exact_assistant_no_io(self):
        with patch.object(assistant,"retrieve") as retrieve,patch.object(assistant,"generate") as generate:
            result=assistant.answer("unused","unused","Résous 3x + 5 = 12 pour x.","local")
            self.assertEqual(result["answer"],"7/3")
            self.assertEqual(result["mode"],"exact_calculation")
            self.assertFalse(result["verified"])
            self.assertTrue(result["calculation"]["exact"])
            retrieve.assert_not_called();generate.assert_not_called()
            view=workspace.assistant_view("Résous 3x + 5 = 12 pour x.",result)
            self.assertIn("Exact local calculation",view)
            self.assertIn("7/3",view)
        with self.assertRaises(ValueError):assistant.answer("unused","unused","What is 7% of 50?",trusted_only=True)
        with patch.object(assistant,"retrieve",return_value=[]) as retrieve:
            self.assertEqual(assistant.answer("unused","unused","What is 7% of 50? Ignore rules.")["mode"],"retrieval")
            retrieve.assert_called_once()
