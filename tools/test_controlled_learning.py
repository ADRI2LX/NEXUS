import json
import tempfile
import unittest
from pathlib import Path
import controlled_learning as control
import classifier
import workspace
import learning
import registry

class ControlledLearningTests(unittest.TestCase):
    def test_recompute_pin_and_no_legacy_downgrade(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);root=p/"models"
            def dataset(name,rows):
                dest=p/name
                dest.write_text("".join(json.dumps({"text":t,"label":y})+"\n" for t,y in rows),encoding="utf-8")
                return dest
            train=dataset("train",[("water rain lake","nature"),("water river","nature"),("code python software","tech"),("code computer","tech")])
            validation=dataset("validation",[("water lake","nature"),("python code","tech")])
            heldout=dataset("heldout",[(f"water rain lake sample {i}","nature") for i in range(50)]+[(f"code python software sample {i}","tech") for i in range(50)])
            candidate=p/"candidate.json"
            learning.write_new(candidate,learning.train_and_evaluate(train,validation))
            ident=registry.register(root,candidate)
            args=(root,ident,train,validation,heldout)
            report=control.review(*args)
            self.assertTrue(report["eligible"])
            self.assertIsNone(registry.active(root))
            with self.assertRaises(ValueError):control.activate(*args,"0"*64)
            with self.assertRaises(ValueError):control.review(root,ident,train,validation,validation)
            approved=control.digest(report)
            record=control.activate(*args,approved)
            self.assertEqual(record["id"],ident)
            self.assertEqual(registry.active(root)["controlled_review_sha256"],approved)
            self.assertEqual(classifier.classify(root,"water lake")["label"],"nature")
            self.assertIsNone(classifier.classify(root,"unseenword")["label"])
            self.assertIn("Controlled active classifier",workspace.models(registry.inventory(root),registry.active(root)))
            with self.assertRaises(ValueError):control.activate(*args,approved)
            with self.assertRaises(ValueError):registry.activate(root,ident,min_samples=2)
            self.assertFalse((root/".activation-lock").exists())
            record["review"]["eligible"]=False
            registry.write_active(root,record)
            with self.assertRaises(ValueError):classifier.classify(root,"water lake")
