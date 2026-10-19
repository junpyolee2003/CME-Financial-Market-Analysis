import unittest
from services.trading.bplus.work15.ls_broker_read_adapter import summarize_broker_read,summarize_evidence_bundle,reconciliation_preflight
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
 def test_preflight_blocks_historical_partial_reads(self):
  rsp={"CIDBQ01500":{"status_code":200,"rsp_cd":"00707","block2":[]},
       "CIDBQ03000":{"status_code":200,"rsp_cd":"00136","block2":[{"cash":"SECRET"}]}}
  r=reconciliation_preflight(rsp)
  self.assertIn("REQUIRED_READS_MISSING",r["blockers"])
  self.assertIn("POSITION_00707_NOT_ATTESTED",r["blockers"])
  self.assertFalse(r["ready_for_authoritative_reconciliation"])
  self.assertNotIn("SECRET",str(r))
 def test_preflight_all_http200_still_not_attested(self):
  rsp={k:{"status_code":200,"rsp_cd":"00000","block2":[]}
   for k in ("CIDBQ01500","CIDBQ03000","CIDBQ01800","CIDBQ02400")}
  r=reconciliation_preflight(rsp)
  self.assertEqual(r["status"],"RECONCILIATION_BLOCKED")
  self.assertIn("BROKER_SPECIFIC_RESULT_NOT_ATTESTED",r["blockers"])
  self.assertEqual(r["orders_sent"],0)
if __name__=="__main__":unittest.main()
