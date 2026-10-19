import unittest
from services.trading.bplus.work15.ls_offline_execution import OfflineExecution,SimulationBlocked,ReconciliationBlocked,reconcile,attest_read_snapshot

def snap(pending=None,positions=None):
 return {key:{"verified":True,"broker_timestamp":"2026-10-19T06:00:00Z","rows":rows}
  for key,rows in (("positions",positions or []),("outstanding_orders",pending or []),("fills",[]),("balance",[]))}

class Tests(unittest.TestCase):
 def test_idempotent_duplicate_and_fill(self):
  e=OfflineExecution();o=e.submit("signal-0000000001","MNQZ26","BUY",1)
  self.assertIs(o,e.submit("signal-0000000001","MNQZ26","BUY",1))
  self.assertEqual(len(e.orders),1)
  e.acknowledge(o.client_id)
  self.assertEqual(e.fill(o.client_id,"fill-1",1),1)
  self.assertEqual(e.fill(o.client_id,"fill-1",1),1)
  self.assertEqual(o.state,"FILLED")
 def test_cancel_and_kill(self):
  e=OfflineExecution();e.submit("signal-0000000002","MNQZ26","SELL",1)
  e.acknowledge("signal-0000000002");e.cancel("signal-0000000002")
  self.assertEqual(e.cancel_ack("signal-0000000002"),"CANCELED")
  self.assertFalse(e.emergency_stop()["flat_verified"])
  with self.assertRaises(SimulationBlocked):e.submit("signal-0000000003","MNQZ26","BUY",1)
 def test_reconnect_unknown_is_blocked(self):
  e=OfflineExecution();e.submit("signal-0000000004","MNQZ26","BUY",1)
  e.reconnect();self.assertEqual(e.orders["signal-0000000004"].state,"RECONCILIATION_REQUIRED")
 def test_unverified_empty_is_not_flat(self):
  s=snap();s["positions"]["verified"]=False
  with self.assertRaises(ReconciliationBlocked):attest_read_snapshot(s)
 def test_reconcile_mismatch_fail_closed(self):
  with self.assertRaises(ReconciliationBlocked):reconcile(snap(pending=[{"client_id":"x","leaves_qty":1}]),{"pending":{},"positions":{}})
 def test_reconcile_verified_empty_snapshot(self):
  self.assertEqual(reconcile(snap(),{"pending":{},"positions":{}})["status"],"SNAPSHOT_RECONCILED")
if __name__=="__main__":unittest.main()
