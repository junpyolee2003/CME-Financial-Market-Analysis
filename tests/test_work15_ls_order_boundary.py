import unittest
from services.trading.bplus.work15.ls_order_boundary import BrokerEvidence,evaluate,send_order,amend_order,cancel_order
class Tests(unittest.TestCase):
 def test_unattested_demo_order_is_blocked(self):
  r=evaluate({"source":"FROZEN_WORK14_PRICE_SHADOW","execution_permitted":False,"contract":"MNQZ26","side":"LONG","signal_id":"a"*32})
  self.assertFalse(r["readiness_evidence_complete"])
  self.assertFalse(r["execution_permitted"])
  self.assertEqual(r["orders_sent"],0)
 def test_full_fake_evidence_does_not_enable_transport(self):
  e=BrokerEvidence(**{k:True for k in BrokerEvidence.__dataclass_fields__})
  r=evaluate({"source":"FROZEN_WORK14_PRICE_SHADOW","execution_permitted":False,"contract":"MNQZ26","side":"HOLD","signal_id":"a"*32},e)
  self.assertTrue(r["readiness_evidence_complete"])
  self.assertFalse(r["execution_permitted"])
  self.assertFalse(r["actual_transport_implemented"])
 def test_all_transport_methods_fail_closed(self):
  for method in (send_order,amend_order,cancel_order):
   with self.assertRaises(PermissionError):method()
if __name__=="__main__":unittest.main()
