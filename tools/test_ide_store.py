import tempfile
import unittest
from pathlib import Path
from ide_store import Store,Conflict,MAX_TEXT
class IDEStoreTests(unittest.TestCase):
    def test_crud_conflict_archive_and_scope(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);lib=root/"library";path=root/"ide.db"
            store=Store(path,lib)
            p=store.create_project("Research")
            key=store.save(p,"Éducation","Maji 100%")
            self.assertEqual(store.projects()[0]["documents"],1)
            self.assertEqual(store.documents(p,"100%")[0]["id"],key)
            self.assertEqual(store.documents(p,"_"),[])
            store.save(p,"Updated","new text",key,1)
            with self.assertRaises(Conflict):store.save(p,"Stale","lost text",key,1)
            self.assertEqual(Store(path,lib).read(key)["body"],"new text")
            store.archive(key,2,True)
            self.assertEqual(store.documents(p),[])
            self.assertEqual(store.documents(p,archived=True)[0]["version"],3)
            store.archive(key,3,False)
            self.assertEqual(store.documents(p)[0]["version"],4)
            with self.assertRaises(ValueError):Store(path,root/"different")
            with self.assertRaises(ValueError):store.save(p,"x","x"*(MAX_TEXT+1))
            with self.assertRaises(ValueError):store.read("../secret")
            with self.assertRaises(ValueError):Store(lib/"ide.db",lib)
if __name__=="__main__":unittest.main()
