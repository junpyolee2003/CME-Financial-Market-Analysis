import unittest
from scripts.work15_feature_audit import feature_audit
class FeatureAuditTests(unittest.TestCase):
    def test_missing_archive(self):
        r=feature_audit("/path/that/does/not/exist.sqlite3")
        self.assertEqual(r["status"],"BLOCKED")
        self.assertFalse(r["execution_permitted"])
    def test_no_model_prediction(self):
        r=feature_audit("/path/that/does/not/exist.sqlite3")
        self.assertFalse(r["model_inference_executed"])
        self.assertFalse(r["production_ready"])
if __name__=="__main__":unittest.main()
