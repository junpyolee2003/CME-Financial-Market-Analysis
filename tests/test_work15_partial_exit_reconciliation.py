"""Fail-closed multi-contract partial protective-exit behavior; no network."""
import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from services.trading.bplus.work15.paper_execution import PaperExecution

def test_partial_exit_cancels_unfilled_remainder_without_reentry(monkeypatch):
    p=PaperExecution.__new__(PaperExecution)
    p.r=SimpleNamespace(
        report={"status":"BROKER_EVIDENCE_VERIFIED"},
        contract="MNQZ26", entry_active=lambda:False,
        fill_manager=SimpleNamespace(status=lambda:{
            "status":"CONFIRMED_FILL_PROTECTION_LEVELS_READY",
            "levels":{"command_id":"entry-1","exit_side":"SELL"},
            "pending_count":1,"position_quantity":2}))
    row={"OvrsFutsOrdNo":"exit-1","OrdQty":3,"ExecQty":1,"CancQty":0,"RjtQty":0}
    p.snapshot=lambda:{"trade_date":"20261021","rows":{"CIDBQ01800":[row]}}
    p.consent_for=lambda entry:{"contract":"MNQZ26"}
    db=MagicMock()
    p.db=db
    cancel_recorded=False
    def execute(sql,*args):
        if sql.startswith("SELECT p.command_id,c.broker_id"):
            return [("exit-cmd","exit-1",time.time()-10)]
        if sql.startswith("SELECT 1 FROM work15_protective_attempt"):
            return SimpleNamespace(fetchone=lambda: ("already-sent",) if cancel_recorded else None)
        return []
    p.db.execute.side_effect=execute
    p.prices_capacity=AsyncMock(side_effect=AssertionError("NO_SECOND_EXIT_QUOTE"))
    issued=[]
    async def reduction(entry,operation,command,block,**kwargs):
        issued.append((entry,operation,block.OvrsFutsOrgOrdNo))
    p.transmit_reduction=reduction
    monkeypatch.setattr("services.trading.bplus.work15.paper_execution.build_sdk_block",
                        lambda tr,values: SimpleNamespace(**values))
    asyncio.run(p.supervise_once())
    assert issued==[("entry-1","CANCEL","exit-1")]
    cancel_recorded=True
    asyncio.run(p.supervise_once())
    assert len(issued)==1

def test_cancelled_remainder_after_partial_fill_cannot_duplicate_exit(monkeypatch):
    p=PaperExecution.__new__(PaperExecution)
    p.r=SimpleNamespace(
        report={"status":"BROKER_EVIDENCE_VERIFIED"},
        contract="MNQZ26",entry_active=lambda:False,
        fill_manager=SimpleNamespace(status=lambda:{
            "status":"CONFIRMED_FILL_PROTECTION_LEVELS_READY",
            "levels":{"command_id":"entry-1","exit_side":"SELL"},
            "pending_count":0,"position_quantity":2}))
    # 1/3 executed and the remaining 2/3 independently cancelled.
    row={"OvrsFutsOrdNo":"exit-1","OrdQty":3,"ExecQty":1,"CancQty":2,"RjtQty":0}
    p.snapshot=lambda:{"trade_date":"20261021","rows":{"CIDBQ01800":[row]}}
    p.consent_for=lambda entry:{"contract":"MNQZ26"}
    p.db=MagicMock()
    p.db.execute.side_effect=lambda sql,*args: (
        [("exit-cmd","exit-1",time.time()-10)]
        if sql.startswith("SELECT p.command_id,c.broker_id") else [])
    p.prices_capacity=AsyncMock(side_effect=AssertionError("RECONCILIATION_REQUIRED_FIRST"))
    p.transmit_reduction=AsyncMock(side_effect=AssertionError("NO_DUPLICATE_REDUCING_ORDER"))
    asyncio.run(p.supervise_once())
    p.transmit_reduction.assert_not_awaited()

def test_inconsistent_exit_quantities_block_before_reorder():
    p=PaperExecution.__new__(PaperExecution)
    p.r=SimpleNamespace(report={"status":"BROKER_EVIDENCE_VERIFIED"},contract="MNQZ26",
        entry_active=lambda:False,fill_manager=SimpleNamespace(status=lambda:{
            "status":"CONFIRMED_FILL_PROTECTION_LEVELS_READY",
            "levels":{"command_id":"entry-1","exit_side":"SELL"},
            "pending_count":0,"position_quantity":2}))
    p.snapshot=lambda:{"trade_date":"20261021","rows":{"CIDBQ01800":[{
        "OvrsFutsOrdNo":"exit-1","OrdQty":3,"ExecQty":2,"CancQty":2,"RjtQty":0}]}}
    p.consent_for=lambda entry:{"contract":"MNQZ26"}
    p.db=MagicMock()
    p.db.execute.side_effect=lambda sql,*args: (
        [("exit-cmd","exit-1",time.time()-10)]
        if sql.startswith("SELECT p.command_id,c.broker_id") else [])
    p.transmit_reduction=AsyncMock()
    import pytest
    with pytest.raises(ValueError,match="EXIT_ORDER_QUANTITY_INCONSISTENT"):
        asyncio.run(p.supervise_once())
    p.transmit_reduction.assert_not_awaited()
