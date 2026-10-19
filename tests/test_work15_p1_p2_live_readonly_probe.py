import asyncio,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from scripts.work15_p1_p2_live_readonly_probe import inspect
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal
class Tests(unittest.TestCase):
 def test_integrated_one_session_no_orders(self):
  class FakeRequest:
   async def req_async(self):
    return {"status_code":200,"rsp_cd":"00707","block2":[]}
  class FakeAcc:
   def CIDBQ01800(self,block):return FakeRequest()
   def CIDBQ02400(self,block):return FakeRequest()
  class FakeTC:
   def on_tc1_message(self,cb):pass
   def on_tc2_message(self,cb):pass
   def on_tc3_message(self,cb):pass
  class FakeReal:
   async def connect(self):pass
   def TC1(self):return FakeTC()
   def TC2(self):return FakeTC()
   def TC3(self):return FakeTC()
  class FakeRoute:
   def accno(self):return FakeAcc()
   def real(self):return FakeReal()
  class FakeSession:
   def overseas_futureoption(self):return FakeRoute()
  with tempfile.TemporaryDirectory() as d:
   journal=BrokerCommandJournal(Path(d)/"probe.sqlite")
   with patch("scripts.work15_p1_p2_live_readonly_probe.blocks",return_value={"CIDBQ01800":object(),"CIDBQ02400":object()}),patch("scripts.work15_p1_p2_live_readonly_probe.classify_no_data",return_value={"sdk_no_data_pattern_match":False}):
    result=asyncio.run(inspect(FakeSession(),"MNQZ26","20261019",1,journal))
   journal.close()
  self.assertEqual(result["status"],"LS_DEMO_READONLY_INTEGRATED_OBSERVATION")
  self.assertFalse(result["broker_account_reconciled"])
  self.assertEqual(result["orders_sent"],0)
  self.assertEqual(result["tc"]["status"],"TC_READONLY_OBSERVATION_COMPLETE")
if __name__=="__main__":unittest.main()
