import json
import tempfile
import unittest
from pathlib import Path
import learning

class LearningTests(unittest.TestCase):
    def datasets(self, root):
        train = root / "train.jsonl"
        test = root / "test.jsonl"
        def write(path, rows):
            path.write_text("\n".join(json.dumps({"text": t, "label": l}) for t,l in rows), encoding="utf-8")
        write(train, [("water river rain", "nature"), ("river water lake", "nature"),
                      ("code python software", "technology"), ("software program code", "technology")])
        write(test, [("rain water", "nature"), ("python code", "technology")])
        return train, test

    def test_training_and_evaluation(self):
        with tempfile.TemporaryDirectory() as root:
            train, test = self.datasets(Path(root))
            result = learning.train_and_evaluate(train, test)
            self.assertEqual(result["evaluation"]["accuracy"], 1.0)
            self.assertEqual(result["evaluation"]["majority_baseline"], 0.5)
            self.assertEqual(result["evaluation"]["status"], "candidate_only")
            self.assertEqual(learning.predict(result["model"], "river")["label"], "nature")
            self.assertEqual(learning.predict(result["model"], "unseen")["status"], "insufficient_vocabulary")
            out = Path(root) / "candidate.json"
            learning.write_new(out, result)
            self.assertTrue(out.exists())
            with self.assertRaises(FileExistsError):
                learning.write_new(out, result)

    def test_rejects_overlap(self):
        with tempfile.TemporaryDirectory() as root:
            train, test = self.datasets(Path(root))
            test.write_text(json.dumps({"text": "WATER river rain!", "label": "nature"}))
            with self.assertRaisesRegex(ValueError, "leakage"):
                learning.train_and_evaluate(train, test)

if __name__ == "__main__":
    unittest.main()
