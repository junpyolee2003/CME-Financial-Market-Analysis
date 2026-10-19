"""Offline checks for the real LS SDK protective dispatch boundary.

No live session, broker order or account inquiry is performed.
"""
import asyncio
import unittest
from unittest.mock import AsyncMock
from services.trading.bplus.work15.protective_executor import (
    ProtectiveExecutor,ProtectiveAction,ProtectiveExecutionBlocked,command_key)
from services.trading.bplus.work15.ls_demo_sdk_adapter import LSDEMOAdapter
from services.trading.bplus.work15.ls_live_admission import LiveAdmission

class Block:
    def __init__(self, values):
        self.values=values
    def model_dump(self,mode="python"):
        return dict(self.values)

def action(**kw):
    base=dict(kind="EXIT",contract="MNQZ26",broker_order_no="",
              broker_position_id="p123",position_side="BUY",quantity=1,
              reconciliation_id="fresh-reconciliation-00001",
              account_verified=True,position_verified=True,
              orders_verified=True,fills_verified=True,pages_verified=True,
              exit_limits_verified=True)
    base.update(kw)
    return ProtectiveAction(**base)

class ProtectiveTests(unittest.TestCase):
    def setUp(self):
        self.adapter=LSDEMOAdapter(journal=None)
        self.adapter.execute_with_attested_gate=AsyncMock(return_value={"status":"BROKER_ACK_NOT_FILL"})
        self.executor=ProtectiveExecutor(self.adapter)
        self.admission=LiveAdmission(scope="LS_PAPER_ONLY",expected_contract="MNQZ26")
    def test_exit_reverses_held_buy(self):
        a=action()
        block=Block(dict(IsuCodeVal="MNQZ26",BnsTpCode="1",OrdQty=1))
        result=asyncio.run(self.executor.dispatch(a,sdk_block=block,admission=self.admission))
        self.assertEqual(result["status"],"BROKER_ACK_NOT_FILL")
        self.adapter.execute_with_attested_gate.assert_awaited_once()
        args=self.adapter.execute_with_attested_gate.await_args.args
        self.assertEqual(args[:2],("NEW",command_key(a)))
    def test_cancel_routes_existing_order(self):
        a=action(kind="CANCEL",broker_order_no="b987")
        block=Block(dict(IsuCodeVal="MNQZ26",OvrsFutsOrgOrdNo="b987"))
        asyncio.run(self.executor.dispatch(a,sdk_block=block,admission=self.admission))
        self.assertEqual(self.adapter.execute_with_attested_gate.await_args.args[0],"CANCEL")
    def test_missing_evidence_blocks(self):
        a=action(pages_verified=False)
        with self.assertRaises(ProtectiveExecutionBlocked):
            asyncio.run(self.executor.dispatch(a,sdk_block=Block(dict(IsuCodeVal="MNQZ26")),admission=self.admission))
        self.adapter.execute_with_attested_gate.assert_not_awaited()
    def test_wrong_exit_side_blocks(self):
        with self.assertRaises(ProtectiveExecutionBlocked):
            asyncio.run(self.executor.dispatch(action(),sdk_block=Block(dict(IsuCodeVal="MNQZ26",BnsTpCode="2",OrdQty=1)),admission=self.admission))
        self.adapter.execute_with_attested_gate.assert_not_awaited()
    def test_missing_admission_blocks(self):
        with self.assertRaises(ProtectiveExecutionBlocked):
            asyncio.run(self.executor.dispatch(action(),sdk_block=Block(dict(IsuCodeVal="MNQZ26")),admission=None))
        self.adapter.execute_with_attested_gate.assert_not_awaited()
if __name__=="__main__":unittest.main()

