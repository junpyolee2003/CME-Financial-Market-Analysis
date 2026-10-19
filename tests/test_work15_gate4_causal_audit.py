import tempfile,unittest
from scripts.work15_gate4_causal_audit import audit
class Tests(unittest.TestCase):
 def test_invalid_snapshot_blocks_without_model_use(self):
  with tempfile.TemporaryDirectory() as d:
   r=audit(d,"missing")
   self.assertEqual(r["status"],"BLOCKED")
   self.assertFalse(r["model_inference_executed"])
   self.assertFalse(r["execution_permitted"])
if __name__=="__main__":unittest.main()
