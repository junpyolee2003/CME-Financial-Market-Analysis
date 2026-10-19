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
 def test_duplicate_id_with_different_payload_locks_execution(self):
  e=OfflineExecution()
  e.submit("signal-0000000010","MNQZ26","BUY",1)
  with self.assertRaises(SimulationBlocked):
   e.submit("signal-0000000010","MNQZ26","SELL",1)
  self.assertTrue(e.kill)
 def test_fill_arriving_after_cancel_request(self):
  e=OfflineExecution()
  key="signal-0000000011"
  e.submit(key,"MNQZ26","BUY",1)
  e.acknowledge(key)
  self.assertEqual(e.cancel(key),"CANCEL_PENDING")
  self.assertEqual(e.fill(key,"late-fill-1",1),1)
  self.assertEqual(e.orders[key].state,"FILLED")
  self.assertEqual(e.cancel_ack(key),"FILLED")
 def test_invalid_fill_id_cannot_mutate(self):
  e=OfflineExecution()
  key="signal-0000000012"
  e.submit(key,"MNQZ26","BUY",1)
  e.acknowledge(key)
  with self.assertRaises(SimulationBlocked):e.fill(key,"",1)
  self.assertEqual(e.orders[key].filled,0)
 def test_reconcile_verified_empty_snapshot(self):
  self.assertEqual(reconcile(snap(),{"pending":{},"positions":{}})["status"],"SNAPSHOT_RECONCILED")
 def test_fill_id_reused_on_another_order_latches_kill(self):
  e=OfflineExecution()
  for id in ("signal-0000000020","signal-0000000021"):
   e.submit(id,"MNQZ26","BUY",1)
   e.acknowledge(id)
  e.fill("signal-0000000020","same-fill-id",1)
  with self.assertRaises(SimulationBlocked):
   e.fill("signal-0000000021","same-fill-id",1)
  self.assertTrue(e.kill)
  self.assertEqual(e.orders["signal-0000000021"].filled,0)
 def test_duplicate_broker_order_ids_block_reconciliation(self):
  p=[{"client_id":"x","leaves_qty":1},{"client_id":"x","leaves_qty":1}]
  with self.assertRaisesRegex(ReconciliationBlocked,"DUPLICATE_BROKER_PENDING_ID"):
   reconcile(snap(pending=p),{"pending":{"x":1},"positions":{}})
 def test_duplicate_broker_position_contracts_block(self):
  p=[{"contract":"MNQZ26","quantity":1},{"contract":"MNQZ26","quantity":1}]
  with self.assertRaisesRegex(ReconciliationBlocked,"DUPLICATE_BROKER_POSITION_CONTRACT"):
   reconcile(snap(positions=p),{"pending":{},"positions":{"MNQZ26":1}})
if __name__=="__main__":unittest.main()
