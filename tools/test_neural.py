import unittest
import neural
class NeuralTests(unittest.TestCase):
    def test_training_and_abstention(self):
        rows=[("water river rain","nature"),("river water lake","nature"),("code python software","technology"),("software program code","technology")]
        model,loss=neural.fit(rows)
        self.assertLess(loss[-1],loss[0])
        self.assertEqual(neural.predict(model,"rain water")["label"],"nature")
        self.assertEqual(neural.predict(model,"python code")["label"],"technology")
        self.assertIsNone(neural.predict(model,"unseen")["label"])
        self.assertEqual(model,neural.fit(rows)[0])
if __name__=="__main__":unittest.main()
