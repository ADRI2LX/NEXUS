import json
import tempfile
import unittest
from pathlib import Path
import registry
import neural
class RegistryTests(unittest.TestCase):
    def test_register_gate_and_tamper(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            root=p/"models"
            candidate=p/"candidate.json"
            model,_=neural.fit([("water rain","nature"),("python code","tech")],epochs=2)
            candidate.write_text(json.dumps({"model":model,"evaluation":{"status":"candidate_only","accuracy":1.0,"majority_baseline":0.5,"test_samples":2,"training_sha256":"a"*64,"test_sha256":"b"*64}}))
            ident=registry.register(root,candidate)
            self.assertEqual(registry.register(root,candidate),ident)
            self.assertEqual(len(registry.inventory(root)),1)
            self.assertIsNone(registry.active(root))
            with self.assertRaises(ValueError):registry.activate(root,ident)
            registry.activate(root,ident,min_samples=2)
            self.assertEqual(registry.active(root)["id"],ident)
            (root/"candidates"/(ident+".json")).write_text("{}")
            with self.assertRaises(ValueError):registry.active(root)
if __name__=="__main__":unittest.main()
