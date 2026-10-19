import unittest
from scripts.work15_pit_join_audit import audit_join
class Tests(unittest.TestCase):
 def test_missing_staging_blocks(self):
  r=audit_join("/missing/macro","/missing/news","/missing/staging.db")
  self.assertEqual(r["status"],"BLOCKED")
  self.assertFalse(r["model_inference_executed"])
  self.assertFalse(r["execution_permitted"])
if __name__=="__main__":unittest.main()
