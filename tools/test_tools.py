import json
import pathlib
import unittest
from unittest.mock import patch
import assistant
import hub

class AssistantTests(unittest.TestCase):
    def test_no_evidence_does_not_call_model(self):
        with patch.object(assistant,"retrieve",return_value=[]),patch.object(assistant,"generate") as model:
            result=assistant.answer("binary","library","water","local")
            self.assertFalse(result["verified"])
            model.assert_not_called()
    def test_retrieval_is_explicitly_unverified(self):
        sources=[{"revision_id":"a"*64,"title":"Lesson","excerpt":"Water"}]
        with patch.object(assistant,"retrieve",return_value=sources):
            result=assistant.answer("binary","library","water")
        self.assertEqual(result["sources"],sources)
        self.assertEqual(result["mode"],"retrieval")
        self.assertFalse(result["verified"])
    def test_model_result_has_separate_sources(self):
        sources=[{"revision_id":"b"*64,"title":"Lesson","excerpt":"Untrusted"}]
        with patch.object(assistant,"retrieve",return_value=sources),patch.object(assistant,"generate",return_value="Generated"):
            result=assistant.answer("binary","library","water","local")
        self.assertEqual(result["answer"],"Generated")
        self.assertFalse(result["verified"])
    def test_template_escapes_query(self):
        rendered=hub.Template(hub.PAGE).substitute(query=hub.html.escape('"><script>',quote=True),content="<p>Safe</p>")
        self.assertNotIn("<script>",rendered)
        self.assertIn("&lt;script&gt;",rendered)
        self.assertIn("<p>Safe</p>",rendered)

if __name__=="__main__":
    unittest.main()
