import unittest
from import_public_corpus import prepare,final_number,clean
from evaluate_public_corpus import evaluate

class PublicCorpusTests(unittest.TestCase):
    def test_split_and_dedup(self):
        row={"question":"How many items?","answer":"Compute <<2+2=4>>4.\n#### 4"}
        other={"question":"Other question?","answer":"#### 5"}
        code={"prompt":"Define a function","code":"def f(): return 1","task_id":10}
        result,meta,dropped=prepare({"gsm8k":{"train":[row,other],"test":[row]},"mbpp":{"test":[code]}})
        self.assertEqual(len(result["test"]),2)
        self.assertEqual(len(result["train"])+len(result["validation"]),1)
        self.assertEqual(dropped,{"gsm8k/train":1})
        self.assertNotIn("<<",result["test"][0]["answer"])
        self.assertEqual(meta["test"][0]["final_number"],"4")
    def test_final(self):
        for s,v in (("text\n#### 1,234","1234"),("#### 1.50","3/2"),("#### -5","-5")):
            self.assertEqual(final_number(s),v)
        for s in ("#### 4 extra","#### 1/0","4","#### NaN","#### 3\nMore"):self.assertIsNone(final_number(s))
    def test_evaluation_no_execution(self):
        a,ma=clean("gsm8k","test",0,{"question":"How many?","answer":"#### 4"})
        b,mb=clean("mbpp","test",0,{"prompt":"Define a function","code":"def f(): return 1","task_id":5})
        from import_public_corpus import sha,compact
        for example,info in ((a,ma),(b,mb)):info["example_sha256"]=sha(compact(example).encode())
        preds=[{"example_sha256":ma["example_sha256"],"generated":"#### 4.0"},{"example_sha256":mb["example_sha256"],"generated":"raise RuntimeError('not executed')"}]
        scores=evaluate([a,b],[ma,mb],preds)["scores"]
        self.assertEqual(scores["gsm8k"]["exact_final"],1)
        self.assertEqual(scores["mbpp"]["python_syntax_valid"],1)
        preds[0]["example_sha256"]="wrong"
        with self.assertRaises(ValueError):evaluate([a,b],[ma,mb],preds)
