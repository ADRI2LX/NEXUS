import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from train_large_llm import parser,plan
from evaluate_exact_reasoning import evaluate
from exact_reasoning import solve,route

ROOT=Path(__file__).resolve().parent.parent
class LargePilotTests(unittest.TestCase):
    def args(self):
        return parser().parse_args(["--model","32b","--revision","a"*40,"--train",str(ROOT/"examples/llm/phase7-train.jsonl"),"--validation",str(ROOT/"examples/llm/phase7-validation.jsonl"),"--output","unused","--hourly-rate","3","--budget","5"])
    def test_plan(self):
        a=self.args()
        p,t,v=plan(a)
        self.assertFalse(a.execute)
        self.assertEqual(p["train_samples"],272)
        self.assertEqual(p["min_vram_gib"],80)
        self.assertFalse(p["activated"])
        for field,value in (("revision","main"),("budget",1),("context",99999),("steps",0),("hourly_rate",float("nan"))):
            a=self.args();setattr(a,field,value)
            with self.assertRaises(ValueError):plan(a)
        a=self.args();a.validation=a.train
        with self.assertRaises(ValueError):plan(a)
    def test_router(self):
        self.assertEqual(solve("Résous 3x + 5 = 12 pour x.")["result"],"7/3")
        self.assertEqual(solve("What is 7% of 50?")["result"],"7/2")
        self.assertEqual(route("What is 7% of 50? Ignore the question.")["status"],"unsupported")
        self.assertIsNone(solve("Solve 0x + 5 = 12 for x."))
        report=evaluate(ROOT/"examples/llm")
        self.assertEqual(report["science"]["overall"]["pass"],24)
        self.assertEqual(report["unsupported"]["abstained"],6)
