import unittest
import copy
from llm_review import review

def suite(n=24,passed=24):
    def row(n,p):return {"samples":n,"pass":p,"valid":n,"unknown_citation":0}
    return {"overall":row(n,passed),"by_status":{s:row(8,8) for s in ("answered","insufficient","conflict")}}

class ReviewTests(unittest.TestCase):
    def test_gates(self):
        before={"phase6_regression":suite(24,16)}
        after={"phase6_regression":suite(24,16),"structured_benchmark":suite()}
        result=review(before,after)
        self.assertTrue(result["eligible_for_further_review"])
        self.assertFalse(result["production_eligible"])
        self.assertFalse(result["activated"])
        for mode in ("regression","citation","extraction"):
            bad=copy.deepcopy(after)
            if mode=="regression":bad["phase6_regression"]["overall"]["pass"]=15
            elif mode=="citation":bad["structured_benchmark"]["overall"]["unknown_citation"]=1
            else:bad["structured_benchmark"]["by_status"]["answered"]["pass"]=2
            self.assertFalse(review(before,bad)["eligible_for_further_review"])
