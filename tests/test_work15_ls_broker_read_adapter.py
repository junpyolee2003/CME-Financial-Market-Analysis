import unittest
from services.trading.bplus.work15.ls_broker_read_adapter import summarize_broker_read,summarize_evidence_bundle
class Tests(unittest.TestCase):
 def test_no_raw_account_or_order_data_exposed(self):
  raw={"status_code":200,"rsp_cd":"00136","header":{"tr_cd":"CIDBQ03000"},"block2":[{"account_number":"PRIVATE999","cash":400000}]}
  output=summarize_broker_read("CIDBQ03000",raw)
  self.assertNotIn("PRIVATE999",str(output))
  self.assertNotIn("400000",str(output))
  self.assertTrue(output["sdk_known_cash_code"])
  self.assertFalse(output["broker_specific_read_verified"])
 def test_position_code_does_not_certify_flat(self):
  output=summarize_broker_read("CIDBQ01500",{"status_code":200,"rsp_cd":"00707","block2":[]})
  self.assertTrue(output["empty_positions_unverified"])
  self.assertFalse(output["reconcile_authorized"])
 def test_missing_order_and_fill_queries_fail_closed(self):
  bundle=summarize_evidence_bundle({"CIDBQ03000":{"status_code":200,"rsp_cd":"00136","block2":[]}})
  self.assertEqual(bundle["parts"]["fills"]["status"],"MISSING_READ")
  self.assertFalse(bundle["authoritative_reconciliation_ready"])
if __name__=="__main__":unittest.main()
