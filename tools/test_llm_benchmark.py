import unittest
import llm_benchmark as b

class BenchmarkTests(unittest.TestCase):
    def test_strict_grounding(self):
        case={"expected":{"status":"answered","answer":"12 m","sources":["A"]},"allowed_sources":["A","B"]}
        self.assertTrue(b.score('{"status":"answered","answer":"12 m","sources":["A"]}',case)["pass"])
        self.assertFalse(b.score('{"status":"answered","answer":"12 m","sources":["B"]}',case)["pass"])
        self.assertTrue(b.score('{"status":"answered","answer":"12 m","sources":["Z"]}',case)["unknown_citation"])
        for output in ['{"status":"answered","answer":"12 m","sources":["A","A"]}','{"status":"answered","answer":"wrong","answer":"12 m","sources":["A"]}','{"status":"answered","answer":"12 m","sources":["A"]} extra','{"status":"insufficient","answer":"12 m","sources":[]}']:
            self.assertFalse(b.score(output,case)["valid"])
        self.assertFalse(b.score('{"status":"answered","answer":"13 m","sources":["A"]}',case)["pass"])
