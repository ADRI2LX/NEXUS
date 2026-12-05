import unittest
from unittest.mock import Mock,patch
import private_ai

class PrivateAiTests(unittest.TestCase):
    def test_selection_is_only_existing_evidence(self):
        session=Mock(is_locked=False)
        session.query.return_value=[{"id":"a"*64,"title":"Title","excerpt":"Exact evidence","excerpt_byte_offset":0,"author_fingerprint":"b"*64}]
        loader=lambda path:({"b"*64:"trusted"},"configured")
        with patch("private_ai.select_local",return_value={"indices":[0]}) as select:
            result=private_ai.answer(session,"question",policy_loader=loader,policy_path="local",model="test",use_model=True)
            self.assertEqual(result["sources"][0]["excerpt"],"Exact evidence")
            select.assert_called_once()
        for invalid in ({"indices":[1]},{"indices":[True]},{"indices":[0,0]},{"indices":[0],"answer":"invented"}):
            with patch("private_ai.select_local",return_value=invalid):
                self.assertEqual(private_ai.answer(session,"question",policy_loader=loader,policy_path="local",model="test",use_model=True)["sources"],[])
        with patch("private_ai.select_local") as select:
            self.assertEqual(private_ai.answer(session,"question",policy_loader=lambda p:({"b"*64:"blocked"},"configured"),policy_path="local",model="test",use_model=True)["sources"],[])
            select.assert_not_called()
        with self.assertRaises(ValueError):private_ai.answer(session,"question",policy_loader=lambda p:(None,"unavailable"),policy_path="local")
