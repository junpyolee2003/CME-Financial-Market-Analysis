"""Work15 step4 static orchestration acceptance: no LS API/network/orders."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock
from services.trading.bplus.work15.cloud_order_loop import (
    Work15CloudOrderLoop, TradingLoopBlocked, BrokerExecutionInputs,
)
from services.trading.bplus.work15.pg_control_lease import ProgramGardenControl
from services.trading.bplus.work15.ls_demo_sdk_adapter import LSDEMOAdapter
from services.trading.bplus.work15.ls_live_admission import LiveAdmission
from services.trading.bplus.work15.protective_supervision import BrokerProtectionSnapshot
from services.trading.bplus.work15.research_order_bridge import OrderCandidate


class CloudLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.clock=[1000.]
        self.control=ProgramGardenControl(Path(self.tmp.name)/"control.sqlite",ttl_seconds=30,clock=lambda:self.clock[0])
        self.adapter=LSDEMOAdapter(MagicMock())
        self.loop=Work15CloudOrderLoop(control=self.control,adapter=self.adapter,expected_contract="MNQZ26")

    def tearDown(self):
        self.control.close()
        self.tmp.cleanup()

    def test_stop_blocks_prepare_before_any_signal_parse(self):
        with self.assertRaisesRegex(TradingLoopBlocked,"STOPPED"):
            self.loop.prepare({},generation=1)

    def test_expired_lease_blocks_prepare(self):
        gen=self.control.start_or_renew("work15-primary")["generation"]
        self.clock[0]+=31
        with self.assertRaisesRegex(TradingLoopBlocked,"STOPPED"):
            self.loop.prepare({},generation=gen)

    def test_other_generation_blocks(self):
        gen=self.control.start_or_renew("work15-primary")["generation"]
        with self.assertRaisesRegex(TradingLoopBlocked,"STOPPED"):
            self.loop.prepare({},generation=gen+1)

    def test_explicit_stop_blocks(self):
        gen=self.control.start_or_renew("work15-primary")["generation"]
        self.control.stop("work15-primary",gen)
        with self.assertRaises(TradingLoopBlocked):
            self.loop.prepare({},generation=gen)

    def test_status_never_equates_pg_lease_to_order_authority(self):
        gen=self.control.start_or_renew("work15-primary")["generation"]
        state=self.loop.status()
        self.assertTrue(state["control"]["workflow_active"])
        self.assertFalse(state["automatic_broker_admission"])

    def test_execute_requires_broker_evidence(self):
        gen=self.control.start_or_renew("work15-primary")["generation"]
        candidate=OrderCandidate("a"*64,"b"*64,"MNQZ26","BUY",1,10.,20.,240,"c"*64)
        async def run():
            return await self.loop.execute(candidate,generation=gen,evidence=None)
        import asyncio
        with self.assertRaisesRegex(TradingLoopBlocked,"BROKER_EVIDENCE_REQUIRED"):
            asyncio.run(run())

    def test_research_only_admission_cannot_transmit(self):
        gen=self.control.start_or_renew("work15-primary")["generation"]
        candidate=OrderCandidate("a"*64,"b"*64,"MNQZ26","BUY",1,10.,20.,240,"c"*64)
        evidence=BrokerExecutionInputs(sdk_order_block=None,side_codes={},admission=LiveAdmission())
        import asyncio
        with self.assertRaisesRegex(TradingLoopBlocked,"PAPER_OPERATOR_RELEASE_REQUIRED"):
            asyncio.run(self.loop.execute(candidate,generation=gen,evidence=evidence))


    def test_active_lease_and_paper_scope_still_block_without_broker_flat_proof(self):
        gen=self.control.start_or_renew("work15-primary")["generation"]
        candidate=OrderCandidate("a"*64,"b"*64,"MNQZ26","BUY",1,10.,20.,240,"c"*64)
        evidence=BrokerExecutionInputs(
            sdk_order_block=None,side_codes={"BUY":"2","SELL":"1"},
            admission=LiveAdmission(scope="LS_PAPER_ONLY",expected_contract="MNQZ26"))
        import asyncio
        with self.assertRaisesRegex(TradingLoopBlocked,"BROKER_PROTECTION_SNAPSHOT_REQUIRED"):
            asyncio.run(self.loop.execute(candidate,generation=gen,evidence=evidence))

    def test_unattested_zero_position_cannot_unlock_orders(self):
        gen=self.control.start_or_renew("work15-primary")["generation"]
        candidate=OrderCandidate("a"*64,"b"*64,"MNQZ26","BUY",1,10.,20.,240,"c"*64)
        evidence=BrokerExecutionInputs(
            sdk_order_block=None,side_codes={"BUY":"2","SELL":"1"},
            admission=LiveAdmission(scope="LS_PAPER_ONLY",expected_contract="MNQZ26"),
            protective_snapshot=BrokerProtectionSnapshot(pending_order_count=0,open_position_count=0,
                                                         unresolved_remote_commands=0))
        import asyncio
        with self.assertRaisesRegex(TradingLoopBlocked,"FLAT_POSITION_AND_ORDERS_NOT_ATTESTED"):
            asyncio.run(self.loop.execute(candidate,generation=gen,evidence=evidence))

if __name__=="__main__": unittest.main()
