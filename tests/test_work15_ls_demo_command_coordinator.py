import unittest
from services.trading.bplus.work15.ls_demo_command_coordinator import Command,DemoCommandCoordinator,CommandBlocked
class Tests(unittest.TestCase):
 def cmd(self,side="BUY"):
  return Command("work15-command-00000001","CIDBT00100","MNQZ26",{"side":side})
 def test_default_does_not_dispatch(self):
  x=DemoCommandCoordinator()
  with self.assertRaises(CommandBlocked):x.run_fake_once(self.cmd())
  self.assertEqual(x.records[self.cmd().command_id]["attempts"],0)
 def test_unknown_timeout_cannot_retry(self):
  def timeout(_):raise TimeoutError()
  x=DemoCommandCoordinator(timeout)
  a=x.run_fake_once(self.cmd(),test_only=True)
  self.assertEqual(a["status"],"UNKNOWN_RECONCILIATION_REQUIRED")
  with self.assertRaises(CommandBlocked):x.run_fake_once(self.cmd(),test_only=True)
  self.assertEqual(x.records[self.cmd().command_id]["attempts"],1)
 def test_fake_ack_not_fill(self):
  x=DemoCommandCoordinator(lambda _:{"fake_ack":True})
  self.assertEqual(x.run_fake_once(self.cmd(),test_only=True)["status"],"FAKE_ACK_NOT_FILL")
  self.assertTrue(x.kill)
 def test_conflicting_idempotency(self):
  x=DemoCommandCoordinator()
  x.stage(self.cmd())
  with self.assertRaises(CommandBlocked):x.stage(self.cmd("SELL"))
 def test_snapshot_does_not_enable_transport(self):
  x=DemoCommandCoordinator()
  self.assertFalse(x.snapshot_gate(True,True,True,True,True,True)["execution_permitted"])
  self.assertFalse(x.snapshot_gate(True,True,False,True,True,True)["read_snapshot_complete"])
if __name__=="__main__":unittest.main()
