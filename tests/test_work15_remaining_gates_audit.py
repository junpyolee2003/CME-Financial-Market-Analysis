import json,tempfile,unittest
from pathlib import Path
from scripts.work15_remaining_gates_audit import check
class Tests(unittest.TestCase):
 def test_all_active_cannot_promote_readiness(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"data/runtime/competition2026/work15_research_shadow.json"
   p.parent.mkdir(parents=True)
   p.write_text(json.dumps({"status":"WAITING_FOR_M15_WARMUP",
                            "execution_permitted":False,"production_ready":False}))
   r=check(d,service_check=lambda n:"active")
   self.assertEqual(r["completed_gate_count"],3)
   self.assertTrue(r["gate6"]["services_all_active"])
   self.assertFalse(r["gate6"]["programgarden_connection_verified"])
   self.assertFalse(r["gate5"]["multi_source_model_inference_executed"])
   self.assertFalse(r["execution_permitted"])
 def test_service_down_does_not_hide_failure(self):
  with tempfile.TemporaryDirectory() as d:
   r=check(d,service_check=lambda n:"inactive")
   self.assertEqual(r["status"],"GATE6_SERVICE_HEALTH_INCOMPLETE")
   self.assertEqual(r["gate6"]["shadow"]["status"],"MISSING_SHADOW_REPORT")
if __name__=="__main__":unittest.main()
