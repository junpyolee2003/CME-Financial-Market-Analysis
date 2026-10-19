"""Work15 integrated LS DEMO transport regression suite.

Only fake SDK sessions are used. No network, credentials, broker order, or VM.
"""
import asyncio
import hashlib
import hmac
import json
import tempfile
import unittest
from dataclasses import asdict,replace
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace

from services.trading.bplus.work15.ls_broker_command_journal import (
    BrokerCommandJournal,JournalBlocked)
from services.trading.bplus.work15.ls_demo_sdk_adapter import LSDEMOAdapter
from services.trading.bplus.work15.ls_live_admission import (
    LiveAdmission,FLAGS,LiveAdmissionBlocked)

KEY=b"test-only-never-deploy-secret-0123456789-0123456789"

class InputBlock:
    def __init__(self,price=21000.25):
        self.price=price
    def model_dump(self,mode="python"):
        return {"OrdDt":"20261019","IsuCodeVal":"MNQZ26","FutsOrdTpCode":"1",
                "BnsTpCode":"2","AbrdFutsOrdPtnCode":"2",
                "OvrsDrvtOrdPrc":self.price,"CndiOrdPrc":0,"OrdQty":1}

class TestIntegratedTransport(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"orders.sqlite"
        self.j=BrokerCommandJournal(self.path)
        self.calls=0

    async def asyncTearDown(self):
        self.j.close()
        self.temp.cleanup()

    def permit(self):
        kwargs={k:True for k in FLAGS}
        return LiveAdmission(scope="LS_PAPER_ONLY",expected_contract="MNQZ26",
             expected_trade_date="20261019",
             initial_equity_usd=100000.0,current_equity_usd=100000.0,
             approved_until_utc=(datetime.now(timezone.utc)+timedelta(seconds=40)).isoformat(),
             **kwargs)

    def sign(self,p):
        return hmac.new(KEY,json.dumps(asdict(p),sort_keys=True,
             separators=(",",":")).encode(),hashlib.sha256).hexdigest()

    def session(self,failure=False):
        outer=self
        class Req:
            async def req_async(self):
                outer.calls+=1
                if failure:raise TimeoutError("fake timeout")
                return SimpleNamespace(status_code=200,rsp_cd="00000",
                    block2=SimpleNamespace(OvrsFutsOrdNo="synthetic-order-id"))
        class Order:
            def CIDBT00100(self,body):
                assert isinstance(body,InputBlock)
                return Req()
        class Route:
            def order(self):return Order()
        class Session:
            def overseas_futureoption(self):return Route()
        return Session()

    async def test_default_no_order_sent(self):
        adapter=LSDEMOAdapter(self.j,self.session())
        with self.assertRaises(LiveAdmissionBlocked):
            await adapter.execute_with_attested_gate(
                "NEW","signal-unique-0000000001",InputBlock(),gate=self.permit())
        self.assertEqual(self.calls,0)

    async def test_operator_signed_single_fake_ack_and_restart_kill(self):
        p=self.permit()
        self.j.rearm_with_operational_signature(p,self.sign(p),KEY)
        a=LSDEMOAdapter(self.j,self.session())
        result=await a.execute_with_attested_gate(
            "NEW","signal-unique-0000000002",InputBlock(),gate=p)
        self.assertEqual(result["status"],"BROKER_ACK_NOT_FILL")
        self.assertEqual(self.calls,1)
        with self.assertRaises(PermissionError):
            await a.execute_with_attested_gate(
                "NEW","signal-unique-0000000002",InputBlock(),gate=p)
        self.assertEqual(self.calls,1)
        self.j.close()
        self.j=BrokerCommandJournal(self.path)
        self.assertTrue(self.j.state()["kill"])

    async def test_timeout_unknown_remains_no_replay(self):
        p=self.permit()
        self.j.rearm_with_operational_signature(p,self.sign(p),KEY)
        a=LSDEMOAdapter(self.j,self.session(failure=True))
        out=await a.execute_with_attested_gate(
            "NEW","signal-unique-0000000003",InputBlock(),gate=p)
        self.assertEqual(out["status"],"UNKNOWN_RECONCILIATION_REQUIRED")
        self.assertEqual(self.j.state()["unknown_count"],1)
        with self.assertRaises(JournalBlocked):
            self.j.rearm_with_operational_signature(p,self.sign(p),KEY)

    async def test_off_tick_rejected_before_sdk(self):
        p=self.permit()
        self.j.rearm_with_operational_signature(p,self.sign(p),KEY)
        with self.assertRaises(LiveAdmissionBlocked):
            await LSDEMOAdapter(self.j,self.session()).execute_with_attested_gate(
                "NEW","signal-unique-0000000004",InputBlock(21000.13),gate=p)
        self.assertEqual(self.calls,0)

if __name__=="__main__":unittest.main()
