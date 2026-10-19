import unittest
from scripts.work15_integrated_readiness import audit
class IntegratedTests(unittest.TestCase):
    def test_missing_archive_fail_closed(self):
        r=audit("/this/path/must/not/exist/work15.db")
        self.assertEqual(r["status"],"BLOCKED")
        self.assertFalse(r["execution_permitted"])
        self.assertFalse(r["model_inference_executed"])
    def test_no_production_admission(self):
        r=audit("/this/path/must/not/exist/work15.db")
        self.assertFalse(r["production_ready"])
if __name__=="__main__":unittest.main()
