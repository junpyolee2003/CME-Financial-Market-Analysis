import asyncio,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal,JournalBlocked
from services.trading.bplus.work15.ls_demo_sdk_adapter import LSDEMOAdapter,DemoDisabled
from services.trading.bplus.work15.ls_demo_broker_reconciliation import reconcile_broker_and_journal
class TestIntegrated(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory()
  self.path=Path(self.tmp.name)/"orders.sqlite"
  self.j=BrokerCommandJournal(self.path)
 def tearDown(self):self.j.close();self.tmp.cleanup()
 def test_restart_unknown_stays_locked(self):
  self.j.stage("unique-command-00000001","CIDBT00100",{"one":1})
  self.j.mark_uncertain("unique-command-00000001")
  self.j.close()
  j=BrokerCommandJournal(self.path)
  self.assertEqual(j.state()["unknown_count"],1)
  with self.assertRaises(JournalBlocked):j.mark_uncertain("unique-command-00000001")
  self.j=j
 def test_duplicate_does_not_resend(self):
  k="unique-command-00000002"
  self.j.stage(k,"CIDBT00100",{"one":1})
  self.assertEqual(self.j.stage(k,"CIDBT00100",{"one":1}),"STAGED_NOT_SENT")
  with self.assertRaises(JournalBlocked):self.j.stage(k,"CIDBT00100",{"one":2})
 def test_event_dedup_and_collision(self):
  self.assertTrue(self.j.event("TC3:f1","hash1"))
  self.assertFalse(self.j.event("TC3:f1","hash1"))
  with self.assertRaises(JournalBlocked):self.j.event("TC3:f1","hash2")
 def test_sdk_order_methods_never_send(self):
  a=LSDEMOAdapter(self.j)
  block=SimpleNamespace(model_dump=lambda **_:{"IsuCodeVal":"MNQZ26"})
  for method in (a.submit,a.amend,a.cancel):
   with self.assertRaises(DemoDisabled):
    asyncio.run(method("unique-order-0000"+method.__name__,block))
 def test_sdk_request_build_uses_official_interface(self):
  class FakeOrder:
   def CIDBT00100(self,body):return ("new",body)
  class FakeRoute:
   def order(self):return FakeOrder()
  class FakeSession:
   def overseas_futureoption(self):return FakeRoute()
  a=LSDEMOAdapter(self.j,FakeSession())
  self.assertEqual(a.build_sdk_request("NEW","inputblock"),("new","inputblock"))
 def test_authority_blocked_even_all_empty(self):
  r={tr:{"status_code":200,"rsp_cd":"00707","block2":[]}
     for tr in ("CIDBQ01500","CIDBQ03000","CIDBQ01800","CIDBQ02400")}
  result=reconcile_broker_and_journal(r,None,None,self.j)
  self.assertFalse(result["execution_permitted"])
  self.assertIn("VERIFIED_BROKER_AND_LOCAL_SNAPSHOTS_REQUIRED",result["reasons"])
 def test_no_paper_session_no_websocket(self):
  with self.assertRaises(DemoDisabled):
   asyncio.run(LSDEMOAdapter(self.j).observe_tc())
if __name__=="__main__":unittest.main()
