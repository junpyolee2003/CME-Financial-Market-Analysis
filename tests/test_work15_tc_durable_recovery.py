"""TC receipt integration and cross-reconciliation: offline fixture, no SDK network."""
import asyncio,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal
from services.trading.bplus.work15.ls_broker_tc_recovery import TCReceiptStore,TCReceiptBlocked
from services.trading.bplus.work15.ls_demo_sdk_adapter import LSDEMOAdapter

def fill(qty="1",fill="0000000001"):
    return SimpleNamespace(body=SimpleNamespace(
        ordr_no="1001",is_cd="MNQZ26",ccls_tm="121300001",
        ccls_no=fill,ccls_q=qty,ccls_prc="21000.25"))

class Tests(unittest.TestCase):
    def test_durable_fill_and_reconciliation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"j.sqlite"
            j=BrokerCommandJournal(p)
            s=TCReceiptStore(j)
            self.assertTrue(s.capture("TC3",fill()))
            self.assertFalse(s.capture("TC3",fill()))
            self.assertEqual(s.summary()["counts"]["TC3"],1)
            self.assertEqual(s.reconcile_fill_ids([{
                "OvrsFutsExecNo":"0000000001","ExecQty":1}],
                broker_read_verified=True)["status"],"TC_BROKER_FILLS_AGREE_RESEARCH_ONLY")
            self.assertEqual(s.reconcile_fill_ids([],broker_read_verified=False)["status"],"BLOCKED")
            j.close()
            j=BrokerCommandJournal(p)
            self.assertEqual(TCReceiptStore(j).summary()["counts"]["TC3"],1)
            self.assertTrue(j.state()["kill"])
            j.close()
    def test_conflicting_execution_replay_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            j=BrokerCommandJournal(Path(d)/"j.sqlite")
            s=TCReceiptStore(j)
            s.capture("TC3",fill())
            with self.assertRaises(TCReceiptBlocked):
                s.capture("TC3",fill("2"))
            self.assertTrue(j.state()["kill"])
            j.close()
    def test_tc_fatal_missing_contract_latches(self):
        class TC:
            def on_tc1_message(self,cb):cb(SimpleNamespace(body=SimpleNamespace(
                ordr_no="1",is_cd="INVALID",ordr_tm="123456")))
            def on_tc2_message(self,cb):pass
            def on_tc3_message(self,cb):pass
        class Real:
            async def connect(self):pass
            def TC1(self):return TC()
            def TC2(self):return TC()
            def TC3(self):return TC()
        class Route:
            def real(self):return Real()
        class Session:
            def overseas_futureoption(self):return Route()
        with tempfile.TemporaryDirectory() as d:
            j=BrokerCommandJournal(Path(d)/"j.sqlite")
            store=TCReceiptStore(j)
            adapter=LSDEMOAdapter(j,Session(),event_sink=store.capture)
            result=asyncio.run(adapter.observe_tc(seconds=.1))
            self.assertEqual(result["status"],"TC_RECEIPT_INTEGRITY_BLOCKED")
            self.assertEqual(result["event_failure_count"],1)
            j.close()
if __name__=="__main__":unittest.main()
