import unittest
from pathlib import Path
from llm_science import reference,score,load,TASKS,review

class ScienceTests(unittest.TestCase):
    def test_references(self):
        for task,args,expected in (
            ("arithmetic",[3,4,5],"17"),("equation",[3,5,12],"7/3"),
            ("percentage",[50,7],"7/2"),("conversion",[3,7],"307"),
            ("speed",[13,4],"13/4"),("density",[21,6],"7/2")):
            for lang in ("fr","en"):
                self.assertEqual(reference({"task":task,"args":args,"lang":lang})[1],expected)
    def test_strict(self):
        self.assertTrue(score('{"result":"7/2"}',"7/2")["pass"])
        self.assertTrue(score('{"result":"3"}',"7/2")["valid"])
        for value in ['{"result":3.5}','{"result":"14/4"}','{"result":"7/0"}','{"result":"7/2","result":"7/2"}','{"result":"7/2"} extra']:
            self.assertFalse(score(value,"7/2")["valid"])
    def test_repository_corpus(self):
        data=Path(__file__).resolve().parent.parent/"examples"/"llm"
        prompts=set();tasks=set()
        for split,n in (("train",48),("validation",12),("heldout",24)):
            cases,_=load(data/f"science-{split}.jsonl",prompts,tasks)
            self.assertEqual(len(cases),n)
        with self.assertRaises(ValueError):load(data/"science-train.jsonl",prompts,tasks)
    def test_review(self):
        science={"overall":{"samples":24,"valid":24,"pass":24},"by_task":{k:{"samples":4,"valid":4,"pass":4} for k in TASKS}}
        before={f"phase{i}_regression":{"overall":{"samples":18,"valid":18,"pass":17,"unknown_citation":0}} for i in range(2,9)}
        after={**before,"science_benchmark":science}
        self.assertTrue(review(before,after)["eligible_for_further_review"])
        self.assertFalse(review(before,after)["activated"])
        science["by_task"]["speed"]["pass"]=2
        self.assertFalse(review(before,after)["eligible_for_further_review"])
