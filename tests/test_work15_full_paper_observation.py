import asyncio,tempfile,unittest
from pathlib import Path
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal
from services.trading.bplus.work15.ls_full_paper_observation import gather,TRS
class TestFullBatch(unittest.TestCase):
 def test_four_reads_tc_and_restart_block(self):
  class Request:
   async def req_async(self):
    return {"status_code":200,"rsp_cd":"00707","block2":[],"header":{"tr_cd":"x"}}
  class Acc:
   def __getattr__(self,tr):
    if tr not in TRS:raise AssertionError("NOT_ALLOWLISTED")
    return lambda block:Request()
  class TC:
   def __getattr__(self,name):
    if not name.startswith("on_tc"):raise AssertionError(name)
    return lambda callback:None
  class Real:
   async def connect(self):pass
   def TC1(self):return TC()
   def TC2(self):return TC()
   def TC3(self):return TC()
  class Route:
   def accno(self):return Acc()
   def real(self):return Real()
   def order(self):raise AssertionError("NEVER_ORDER")
  class Session:
   def overseas_futureoption(self):return Route()
  with tempfile.TemporaryDirectory() as directory:
   path=Path(directory)/"journal.sqlite"
   j=BrokerCommandJournal(path)
   j.stage("work15-unknown-request-0001","CIDBT00100",{"x":"y"})
   j.mark_uncertain("work15-unknown-request-0001")
   j.close()
   j=BrokerCommandJournal(path)
   out=asyncio.run(gather(Session(),"MNQZ26","20261019",1,j,
             block_factory=lambda c,d:{tr:object() for tr in TRS}))
   j.close()
  self.assertEqual(set(out["tr_results"]),set(TRS))
  self.assertEqual(out["tc"]["status"],"TC_READONLY_OBSERVATION_COMPLETE",out["tc"])
  self.assertEqual(out["unknown_command_count"],1)
  self.assertFalse(out["broker_account_reconciled"])
  self.assertEqual(out["orders_sent"],0)
if __name__=="__main__":unittest.main()
