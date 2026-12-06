import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from compare_large_llm import prepare,summarize,parser
from import_public_corpus import compact,sha,prepare as prepare_public,write_rows
from build_large_corpus import evidence,numeric

class CompareTests(unittest.TestCase):
    def fixture(self,root):
        corpus=root/"corpus";corpus.mkdir()
        run=root/"run";run.mkdir();adapter=run/"adapter";adapter.mkdir()
        train=write_rows(corpus/"train.jsonl",[{"question":"Train only","answer":"x"}])
        val=write_rows(corpus/"validation.jsonl",[{"question":"Validation only","answer":"y"}])
        synthetic=[numeric("equation",2000,0,"en")]+[evidence("truth","heldout",2000,0,"en",s) for s in ("answered","insufficient","conflict")]
        syn=write_rows(corpus/"synthetic-heldout.jsonl",synthetic)
        pub,meta,_=prepare_public({"gsm8k":{"test":[{"question":"Two plus two?","answer":"#### 4"}]},"mbpp":{"test":[{"prompt":"Make a function","code":"def f(): return 1","task_id":1}]}})
        test=write_rows(corpus/"public-test.jsonl",pub["test"])
        test["provenance"]=write_rows(corpus/"public-test-provenance.jsonl",meta["test"])
        (corpus/"manifest.json").write_text(json.dumps({"format":"nexus-public-curriculum-v1","combined":{"train":train,"validation":val,"synthetic_heldout":syn},"public":{"test":test}}))
        (adapter/"adapter_config.json").write_text(json.dumps({"base_model_name_or_path":"Qwen/Qwen3-32B","peft_type":"LORA"}))
        (adapter/"adapter_model.safetensors").write_bytes(b"fixture only")
        hashes={p.name:sha(p.read_bytes()) for p in adapter.iterdir()}
        (run/"report.json").write_text(json.dumps({"model":"Qwen/Qwen3-32B","revision":"a"*40,"training_complete":True,"optimizer_steps":20,"steps":20,"train_sha256":train["sha256"],"validation_sha256":val["sha256"],"adapter_sha256":hashes}))
        a=parser().parse_args(["--model","32b","--revision","a"*40,"--corpus",str(corpus),"--run",str(run),"--output",str(root/"out"),"--hourly-rate","3","--budget","5"])
        return a,adapter
    def test_paired_plan_and_corruption(self):
        with TemporaryDirectory() as d:
            a,adapter=self.fixture(Path(d))
            plan,rows,_=prepare(a)
            self.assertEqual(len(rows),6);self.assertFalse(a.execute)
            self.assertEqual(plan,prepare(a)[0])
            correct=[r["answer"] for _,r,_ in rows]
            bad=["nonsense"]*len(rows)
            report=summarize(rows,bad,correct)
            self.assertTrue(report["eligible_for_further_review"])
            self.assertEqual(report["groups"]["gsm8k"]["candidate"],1)
            self.assertEqual(report["groups"]["mbpp"]["metric"],"syntax_valid")
            self.assertFalse(report["activated"])
            self.assertFalse(summarize(rows,correct,bad)["eligible_for_further_review"])
            with self.assertRaises(ValueError):summarize(rows,correct,[])
            (adapter/"adapter_model.safetensors").write_bytes(b"corruption")
            with self.assertRaises(ValueError):prepare(a)
    def test_budget_and_split_integrity(self):
        with TemporaryDirectory() as d:
            a,_=self.fixture(Path(d));a.budget=1
            with self.assertRaises(ValueError):prepare(a)
            a.budget=5
            (a.corpus/"public-test.jsonl").write_text("tampered")
            with self.assertRaises(ValueError):prepare(a)
