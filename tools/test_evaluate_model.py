import json
import tempfile
import unittest
from pathlib import Path
import learning
import neural
import registry
import evaluate_model
class EvaluationTests(unittest.TestCase):
    def test_recompute_and_reject_overlap(self):
        with tempfile.TemporaryDirectory() as name:
            d=Path(name)
            def dataset(name,rows):
                p=d/name
                p.write_text("".join(json.dumps({"text":t,"label":y})+"\n" for t,y in rows),encoding="utf-8")
                return p
            train=dataset("train",[("river water","nature"),("rain lake","nature"),("python code","tech"),("computer software","tech")])
            test=dataset("test",[("water rain","nature"),("python software","tech")])
            held=dataset("held",[("lake river","nature"),("computer code","tech")])
            candidate=d/"candidate.json"
            learning.write_new(candidate,neural.train_and_evaluate(train,test))
            ident=registry.register(d/"models",candidate)
            report=evaluate_model.evaluate(d/"models",ident,train,held)
            self.assertEqual(report["samples"],2)
            self.assertEqual(report["accuracy"],1.0)
            self.assertEqual(len(report["predictions"]),2)
            with self.assertRaises(ValueError):evaluate_model.evaluate(d/"models",ident,train,test)
            with self.assertRaises(ValueError):evaluate_model.evaluate(d/"models",ident,train,train)
            with self.assertRaises(ValueError):evaluate_model.evaluate(d/"models",ident,held,test)
if __name__=="__main__":unittest.main()
