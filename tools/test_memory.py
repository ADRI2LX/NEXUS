import tempfile
import unittest
from pathlib import Path
import memory
class MemoryTests(unittest.TestCase):
    def test_isolation_persistence_and_removal(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            db=root/"memory.sqlite"
            lib=root/"a"
            session=memory.new(db,lib,"Research")
            response={"answer":"Unverified answer","verified":False,"sources":[]}
            memory.remember(db,lib,session,"question",response)
            self.assertEqual(memory.history(db,lib,session)[0]["response"],response)
            self.assertEqual(memory.sessions(db,lib)[0]["turns"],1)
            self.assertEqual(memory.sessions(db,root/"b"),[])
            with self.assertRaises(ValueError):memory.history(db,root/"b",session)
            with self.assertRaises(ValueError):memory.remember(db,lib,session,"q",dict(response,verified=True))
            memory.forget(db,lib,session)
            self.assertEqual(memory.sessions(db,lib),[])
            with self.assertRaises(ValueError):memory.history(db,lib,session)
if __name__=="__main__":unittest.main()
