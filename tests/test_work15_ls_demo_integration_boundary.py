import unittest
from services.trading.bplus.work15.ls_demo_integration_boundary import (
 ResearchToDemoBoundary, Intent, ActivationBlocked)
from services.trading.bplus.work15.ls_order_boundary import BrokerEvidence
class TestIntegration(unittest.TestCase):
 def setUp(self):self.x=ResearchToDemoBoundary()
 def test_stage_does_not_send(self):
  i=Intent("signal-0000000091","MNQZ26","BUY",1)
  a=self.x.stage(i);b=self.x.stage(i)
  self.assertEqual(a["status"],"DRAFT_NOT_SENT")
  self.assertTrue(b["duplicate"])
  self.assertEqual(a["orders_sent"],0)
  self.assertTrue(self.x.sim.kill)
 def test_conflicting_replay_triggers_kill(self):
  self.x.stage(Intent("signal-0000000092","MNQZ26","BUY",1))
  with self.assertRaises(ActivationBlocked):
   self.x.stage(Intent("signal-0000000092","MNQZ26","SELL",1))
  self.assertTrue(self.x.sim.kill)
 def test_no_mutating_transport(self):
  for action in (self.x.send,self.x.amend,self.x.cancel):
   with self.assertRaises(ActivationBlocked):action()
 def test_all_positive_fake_evidence_not_enough(self):
  ev=BrokerEvidence(**{k:True for k in BrokerEvidence.__dataclass_fields__})
  p=self.x.preview(Intent("signal-0000000093","MNQZ26","SELL",1),ev)
  self.assertFalse(p["execution_permitted"])
  self.assertIn("KILL_LATCHED",p["blockers"])
 def test_unverified_raw_reads_do_not_promote(self):
  r={tr:{"status_code":200,"rsp_cd":"00000","block2":[]}
    for tr in ("CIDBQ01500","CIDBQ03000","CIDBQ01800","CIDBQ02400")}
  v=self.x.reconcile_readonly(r,None,None)
  self.assertEqual(v["status"],"BROKER_RECONCILIATION_BLOCKED")
  self.assertEqual(v["orders_sent"],0)
 def test_rejected_sizing(self):
  with self.assertRaises(ActivationBlocked):
   self.x.stage(Intent("signal-0000000094","MNQZ26","BUY",2))
if __name__=="__main__":unittest.main()
