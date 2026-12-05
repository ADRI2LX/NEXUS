import json,tempfile,unittest
from pathlib import Path
import classifier,learning,neural,registry
class ClassifierTests(unittest.TestCase):
    def test_explicit_heldout_approval_and_abstention(self):
        with tempfile.TemporaryDirectory() as name:
            d=Path(name)
            def dataset(name,rows):
                p=d/name;p.write_text("".join(json.dumps({"text":t,"label":y})+"\n" for t,y in rows),encoding="utf-8");return p
            train=dataset("train",[("river water","nature"),("rain lake","nature"),("python code","tech"),("computer software","tech")])
            test=dataset("test",[("water rain","nature"),("python software","tech")])
            held=dataset("held",[("lake river","nature"),("computer code","tech")])
            path=d/"model.json";learning.write_new(path,neural.train_and_evaluate(train,test))
            root=d/"models";ident=registry.register(root,path)
            with self.assertRaises(FileNotFoundError):classifier.classify(root,"river")
            with self.assertRaises(ValueError):classifier.approve(root,ident,train,held)
            with self.assertRaises(ValueError):classifier.approve(root,ident,train,test,2)
            result=classifier.approve(root,ident,train,held,2)
            self.assertEqual(result["accuracy"],1.0)
            result=classifier.classify(root,"lake river")
            self.assertEqual(result["label"],"nature");self.assertFalse(result["verified"])
            self.assertIsNone(classifier.classify(root,"zzzzunknown")["label"])
            (root/"candidates"/(ident+".json")).write_text("{}")
            with self.assertRaises(ValueError):classifier.classify(root,"river")
if __name__=="__main__":unittest.main()
