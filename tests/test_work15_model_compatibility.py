import unittest
from scripts.work15_model_compatibility import run
class Tests(unittest.TestCase):
    def test_no_model_root(self):
        r=run()
        self.assertEqual(r["reason"],"MODEL_ROOT_REQUIRED")
        self.assertFalse(r["execution_permitted"])
    def test_missing_archive(self):
        r=run("/missing/ls-demo.sqlite3","/missing/model")
        self.assertEqual(r["reason"],"STAGING_NOT_FOUND")
        self.assertFalse(r["model_inference_executed"])
if __name__=="__main__":unittest.main()
