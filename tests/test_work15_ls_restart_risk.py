import unittest,json
from services.trading.bplus.work15.ls_restart_risk import checkpoint,restore,risk_admission
from services.trading.bplus.work15.ls_offline_execution import OfflineExecution,SimulationBlocked
from services.trading.bplus.risk import AccountRisk
class Tests(unittest.TestCase):
 def test_restart_blocks_inflight(self):
  e=OfflineExecution();e.submit("signal-0000000071","MNQZ26","BUY",1)
  r=restore(checkpoint(e))
  self.assertTrue(r.kill)
  self.assertEqual(r.orders["signal-0000000071"].state,"RECONCILIATION_REQUIRED")
 def test_modified_checkpoint_rejected(self):
  e=OfflineExecution()
  d=json.loads(checkpoint(e));d["state"]["kill"]=True
  with self.assertRaises(SimulationBlocked):restore(json.dumps(d))
 def test_risk_soft_and_hard_lockout(self):
  risk=AccountRisk(100000)
  self.assertTrue(risk_admission(risk,100000)["offline_new_order_allowed"])
  self.assertFalse(risk_admission(risk,93999)["offline_new_order_allowed"])
  self.assertEqual(risk_admission(risk,89999)["risk_state"],"HARD_LOCKOUT")
  self.assertFalse(risk_admission(risk,120000)["offline_new_order_allowed"])
 def test_no_broker_permission_even_normal_risk(self):
  r=risk_admission(AccountRisk(100000),100000)
  self.assertFalse(r["execution_permitted"])
  self.assertFalse(r["broker_orders_allowed"])
if __name__=="__main__":unittest.main()
