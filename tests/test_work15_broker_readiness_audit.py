import tempfile,unittest
from pathlib import Path
from scripts.work15_broker_readiness_audit import audit
class Tests(unittest.TestCase):
 def test_empty_project_stays_blocked(self):
  with tempfile.TemporaryDirectory() as d:
   r=audit(Path(d),check_service=lambda n:"inactive")
   self.assertFalse(r["execution_permitted"])
   self.assertFalse(r["production_ready"])
   self.assertEqual(r["orders_submitted"],0)
   self.assertFalse(r["broker_account_permission_verified"])
 def test_catalog_contains_independent_query_and_cancel(self):
  with tempfile.TemporaryDirectory() as d:
   r=audit(Path(d),check_service=lambda n:"active")
   self.assertEqual(r["official_overseas_futures_tr_catalog"]["cancel"],"CIDBT01000")
   self.assertEqual(r["official_overseas_futures_tr_catalog"]["order_fill_detail"],"CIDBQ02400")
   self.assertEqual(r["external_order_api_requests_made"],0)
if __name__=="__main__":unittest.main()
