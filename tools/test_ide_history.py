import tempfile
import unittest
from pathlib import Path
from ide_store import Store,Conflict,MAX_HISTORY
class HistoryTests(unittest.TestCase):
    def test_restore_retention_and_migration(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);store=Store(root/"ide.db",root/"library")
            p=store.create_project("Research");key=store.save(p,"Original","first")
            store.save(p,"Second","second",key,1)
            store.restore_revision(key,2,1)
            self.assertEqual(store.read(key)["body"],"first")
            self.assertEqual(store.revision(key,2)["body"],"second")
            with self.assertRaises(Conflict):store.restore_revision(key,2,1)
            store.archive(key,3,True)
            with self.assertRaises(Conflict):store.restore_revision(key,4,1)
            store.archive(key,4,False)
            for version in range(5,60):store.save(p,"Updated",str(version),key,version)
            self.assertEqual(len(store.history(key)),MAX_HISTORY)
            with self.assertRaises(ValueError):store.revision(key,1)
            with store.connection() as db:
                db.execute("DROP TABLE document_history")
                db.execute("PRAGMA application_id=0")
                db.execute("PRAGMA user_version=0")
            migrated=Store(root/"ide.db",root/"library")
            self.assertEqual(migrated.history(key)[0]["version"],60)
            self.assertEqual(migrated.revision(key,60)["body"],"59")
if __name__=="__main__":unittest.main()
