import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from large_checkpoint import seal,validate,select,REQUIRED,write_session_report
from train_large_llm import parser,plan,run

ROOT=Path(__file__).resolve().parent.parent
class CheckpointTests(unittest.TestCase):
    def fixture(self,out):
        a=parser().parse_args(["--model","32b","--revision","a"*40,"--train",str(ROOT/"examples/llm/phase7-train.jsonl"),"--validation",str(ROOT/"examples/llm/phase7-validation.jsonl"),"--output",str(out),"--hourly-rate","3","--budget","5"])
        config,_,_=plan(a)
        p=out/"checkpoints"/"checkpoint-20"
        p.mkdir(parents=True)
        for name in REQUIRED:
            (p/name).write_bytes(b"test-only")
        (p/"trainer_state.json").write_text(json.dumps({"global_step":20}))
        versions={"torch":"fixture"}
        seal(p,config,versions)
        return a,config,p,versions
    def test_resume_contract(self):
        with TemporaryDirectory() as d:
            a,config,p,versions=self.fixture(Path(d))
            self.assertEqual(select(a.output,config,20,versions),p)
            a.resume_step=20
            with self.assertRaises(ValueError):run(a)
            a.trust_local_checkpoint=True
            run(a) # dry-run only, no torch or downloads
            with self.assertRaises(ValueError):validate(p,{**config,"steps":101})
            with self.assertRaises(ValueError):validate(p,config,{"torch":"different"})
            (p.parent/"checkpoint-40").mkdir()
            with self.assertRaises(ValueError):select(a.output,config,20)
            (p.parent/"checkpoint-40").rmdir()
            (p/"optimizer.pt").write_bytes(b"corrupt")
            with self.assertRaises(ValueError):validate(p,config,versions)
    def test_missing_checkpoint_component(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"checkpoint-20";p.mkdir()
            (p/"trainer_state.json").write_text('{"global_step":20}')
            with self.assertRaises(ValueError):seal(p,{}, {})

    def test_partial_report_preserves_resume(self):
        with TemporaryDirectory() as d:
            a,config,p,versions=self.fixture(Path(d))
            report={"optimizer_steps":20,"steps":100,"training_complete":False}
            partial=write_session_report(a.output,report)
            self.assertTrue(partial.name.startswith("partial-report-20-"))
            self.assertFalse((a.output/"report.json").exists())
            a.resume_step=20;a.trust_local_checkpoint=True
            run(a)
            complete=write_session_report(a.output,{"optimizer_steps":100,"steps":100,"training_complete":True})
            self.assertEqual(complete.name,"report.json")
            self.assertTrue(partial.exists())
            with self.assertRaises(ValueError):run(a)
            with self.assertRaises(ValueError):write_session_report(a.output,{"optimizer_steps":20,"steps":100,"training_complete":True})
