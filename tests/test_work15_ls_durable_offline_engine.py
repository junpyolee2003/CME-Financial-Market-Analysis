import json
import tempfile
import unittest
from pathlib import Path

from services.trading.bplus.work15.ls_durable_offline_engine import DurableOfflineEngine
from services.trading.bplus.work15.ls_offline_execution import SimulationBlocked

class TestP2DurableOffline(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory()
  self.addCleanup(self.temp.cleanup)
  self.path=Path(self.temp.name)/"private"/"sim.json"
 def make_engine(self):
  return DurableOfflineEngine(self.path,100000)
 def test_atomic_creation_and_explicit_offline_rearm(self):
  s=self.make_engine()
  self.assertTrue(s.open()["status"].endswith("KILL_LATCHED"))
  self.assertTrue(s.status()["kill"])
  self.assertEqual(s.start_new_simulation()["execution_permitted"],False)
  self.assertFalse(s.status()["kill"])
  self.assertEqual(self.path.stat().st_mode & 0o777,0o600)
  self.assertFalse(s.status()["execution_permitted"])
 def test_restart_requires_reconciliation(self):
  s=self.make_engine();s.open();s.start_new_simulation()
  s.submit("signal-0000000011","MNQZ26","BUY",1,100000)
  t=self.make_engine();t.open()
  self.assertTrue(t.status()["kill"])
  self.assertEqual(t.status()["pending_reconciliation"],1)
  with self.assertRaises(SimulationBlocked):t.start_new_simulation()
  with self.assertRaises(SimulationBlocked):t.submit("signal-0000000012","MNQZ26","BUY",1,100000)
 def test_duplicate_id_and_cancel_late_fill(self):
  s=self.make_engine();s.open();s.start_new_simulation()
  key="signal-0000000013"
  s.submit(key,"MNQZ26","BUY",1,100000)
  s.acknowledge(key);s.cancel(key)
  s.fill(key,"fill-late-1",1)
  self.assertEqual(s.cancel_ack(key),"FILLED")
  self.assertEqual(s.status()["simulated_order_count"],1)
 def test_loss_latch_blocks(self):
  s=self.make_engine();s.open();s.start_new_simulation()
  with self.assertRaises(SimulationBlocked):s.submit("signal-0000000014","MNQZ26","BUY",1,89999)
  self.assertTrue(s.status()["kill"])
  self.assertEqual(s.status()["risk_state"],"HARD_LOCKOUT")
  with self.assertRaises(SimulationBlocked):s.submit("signal-0000000015","MNQZ26","BUY",1,120000)
 def test_external_change_does_not_silently_continue(self):
  s=self.make_engine();s.open();s.start_new_simulation()
  data=json.loads(self.path.read_text());data["sha256"]="0"*64
  self.path.write_text(json.dumps(data))
  with self.assertRaises(SimulationBlocked):s.submit("signal-0000000016","MNQZ26","BUY",1,100000)
  self.assertTrue(s.status()["kill"])
 def test_kill_switch_requires_manual_broker_action(self):
  s=self.make_engine();s.open();s.start_new_simulation()
  outcome=s.kill_switch()
  self.assertTrue(outcome["manual_broker_action_required"])
  self.assertFalse(outcome["flat_verified"])
  self.assertFalse(s.status()["execution_permitted"])
 def test_fill_conflict_is_latched_and_checkpointed(self):
  s=self.make_engine();s.open();s.start_new_simulation()
  for key in ("signal-0000000017","signal-0000000018"):
   s.submit(key,"MNQZ26","BUY",1,100000);s.acknowledge(key)
  s.fill("signal-0000000017","same-fill",1)
  with self.assertRaises(SimulationBlocked):s.fill("signal-0000000018","same-fill",1)
  self.assertTrue(s.status()["kill"])
  t=self.make_engine();t.open()
  self.assertTrue(t.status()["kill"])
if __name__=="__main__":unittest.main()
