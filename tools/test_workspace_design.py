import unittest
import workspace

class WorkspaceDesignTests(unittest.TestCase):
    def test_styles_and_real_navigation(self):
        body=workspace.page("Overview","/",workspace.overview({"total":0,"entries":[]},[]),"0.48.0")
        self.assertIn("prefers-color-scheme:dark",body)
        self.assertIn("--bg:#f5f3ed",body)
        self.assertIn('class="toolcard ai" href="/assistant"',body)
        self.assertIn("No documents found.",body)
        self.assertNotIn('href="/compose"',body)
        self.assertNotIn("$css",body)
        self.assertNotIn("--bg:#0b141b",body)
        self.assertEqual(body.count("<style>"),1)
    def test_user_content_is_escaped(self):
        body=workspace.cards([{"id":"a"*64,"title":"<script>bad</script>","excerpt":"<img src=x>"}])
        self.assertIn("&lt;script&gt;",body)
        self.assertNotIn("<script>",body)
        self.assertNotIn("<img",body)
if __name__=="__main__":unittest.main()
