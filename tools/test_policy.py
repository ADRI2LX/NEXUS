import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import policy
class PolicyTests(unittest.TestCase):
    def test_block_and_strict(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"trust.json"
            path.write_text(json.dumps({"authors":{"a"*64:"trusted","b"*64:"blocked"}}))
            sources=[{"revision_id":x*64,"excerpt":"text"} for x in "abc"]
            def run(args,**kwargs):
                from types import SimpleNamespace
                return SimpleNamespace(stdout=json.dumps({"id":args[-1],"author":args[-1]}))
            with patch.object(policy.subprocess,"run",side_effect=run):
                self.assertEqual([r["author_status"] for r in policy.filter_sources("bin","lib",sources,path)],["trusted","unknown"])
                self.assertEqual(len(policy.filter_sources("bin","lib",sources,path,True)),1)
            path.write_text('{"authors":{"bad":"trusted"}}')
            with self.assertRaises(ValueError):policy.load(path)
if __name__=="__main__":unittest.main()
