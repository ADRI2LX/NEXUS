import unittest
from unittest.mock import Mock
import private_library as p

class PrivateLibraryTest(unittest.TestCase):
    def test_form_rejects_duplicate_secret_and_invalid_id(self):
        self.assertEqual(p.parse(b"csrf=token&action=browse&offset=0","token"),{"action":"browse","offset":0,"limit":20})
        for raw in (b"csrf=token&action=read&id=../secret",b"csrf=token&action=lock&extra=x",b"csrf=token&csrf=token&action=lock"):
            with self.assertRaises(ValueError):p.parse(raw,"token")
        with self.assertRaises(PermissionError):p.parse(b"csrf=bad&action=lock","token")
    def test_locked_view_and_post_only_escaped_results(self):
        session=Mock(is_locked=False,author=None)
        result={"entries":[{"title":"<script>private","id":"a"*64}],"offset":0,"total":1}
        html=p.view(session,"token",{"action":"browse"},result)
        self.assertIn("&lt;script&gt;private",html)
        self.assertNotIn("<script>",html)
        self.assertIn('method="post"',html)
        self.assertNotIn("?id=",html)
        session.is_locked=True
        self.assertNotIn("private&lt;",p.view(session,"token"))
        self.assertIn("Restart",p.view(session,"token"))

    def test_publication_form_and_recovery(self):
        raw=b"csrf=token&action=publish&title=Title&text=%3Cscript%3E&parent=&source=&confirm=yes"
        request=p.parse(raw,"token")
        self.assertEqual(request["publication"]["text"],"<script>")
        self.assertIn("&lt;script&gt;",p.rejected_publication("token",request,True))
        with self.assertRaises(ValueError):p.parse(raw.replace(b"confirm=yes",b"confirm=no"),"token")
        with self.assertRaises(ValueError):p.parse(raw+b"&key=private","token")

    def test_download_and_attachment_form(self):
        ident="a"*64
        self.assertEqual(p.parse(("csrf=token&action=download&id="+ident).encode(),"token"),{"action":"download","id":ident})
        self.assertIn('enctype="multipart/form-data"',p.attachment_form("token"))
        with self.assertRaises(ValueError):p.parse_upload("multipart/form-data; boundary=missing",b"garbage","token")

    def test_private_truth_forms(self):
        ident="a"*64
        self.assertEqual(p.parse(("csrf=token&action=provenance&id="+ident).encode(),"token"),{"action":"provenance","id":ident})
        self.assertEqual(p.parse(("csrf=token&action=quote&id="+ident+"&quote=exact").encode(),"token"),{"action":"quote","id":ident,"quote":"exact"})
        with self.assertRaises(ValueError):p.parse(("csrf=token&action=quote&id="+ident+"&quote=").encode(),"token")

    def test_trust_summary_strict_and_read_only(self):
        import tempfile
        from pathlib import Path
        import json
        a,b,c="a"*64,"b"*64,"c"*64
        result={"authors":[{"fingerprint":a,"revisions":2},{"fingerprint":b,"revisions":1},{"fingerprint":c,"revisions":3}]}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"policy.json"
            path.touch(mode=0o600)
            path.write_text(json.dumps({"authors":{a:"trusted",b:"blocked"}}))
            before=path.read_bytes()
            checked=p.trust_summary(result,"provenance",path)
            self.assertEqual(checked["trust_counts"],{"trusted":2,"blocked":1,"unknown":3,"not assessed":0})
            self.assertEqual(p.trust_summary({"source_author":b},"quote",path)["author_trust_status"],"blocked")
            self.assertEqual(path.read_bytes(),before)
            self.assertNotIn("trust_status",result["authors"][0])
            path.write_text('{"authors":{},"authors":{}}')
            self.assertEqual(p.trust_summary(result,"provenance",path)["policy_state"],"unavailable")
            self.assertEqual(p.trust_summary(result,"provenance",path)["trust_counts"]["not assessed"],6)
            path.unlink()
            self.assertEqual(p.trust_summary(result,"provenance",path)["policy_state"],"unavailable")
            self.assertEqual(p.trust_summary(result,"provenance",None)["policy_state"],"not configured")

    def test_comparison_form(self):
        a,b="a"*64,"b"*64
        self.assertEqual(p.parse(("csrf=token&action=compare&before="+a+"&after="+b).encode(),"token"),{"action":"compare","before":a,"after":b})
        with self.assertRaises(ValueError):p.parse(("csrf=token&action=compare&before="+a+"&after=../path").encode(),"token")

    def test_structured_claim_form(self):
        a,b="a"*64,"b"*64
        base=("csrf=token&action=compare_field&before="+a+"&after="+b+"&label=").encode()
        self.assertEqual(p.parse(base+b"Count","token"),{"action":"compare_field","before":a,"after":b,"label":"Count"})
        for label in (b"",b"Count%3A",b"Count%0A",b"%20Count"):
            with self.assertRaises(ValueError):p.parse(base+label,"token")

    def test_context_field_form(self):
        a,b="a"*64,"b"*64
        base=("csrf=token&action=compare_field&before="+a+"&after="+b+"&label=Count").encode()
        self.assertEqual(p.parse(base+b"&context_label=Study","token")["context_label"],"Study")
        self.assertNotIn("context_label",p.parse(base+b"&context_label=","token"))
        for context in (b"Count",b"Date%3A",b"%0ADate"):
            with self.assertRaises(ValueError):p.parse(base+b"&context_label="+context,"token")
