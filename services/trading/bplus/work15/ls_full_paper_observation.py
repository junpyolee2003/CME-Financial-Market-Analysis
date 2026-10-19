"""Single-session P1/P2 paper account inquiry, TC capture, reconciliation and recovery.

Read only by design: the three CIDBT order TRs are NEVER invoked. Zero rows,
00707, no TC events or stale order journals never certify broker-flat.
"""
from __future__ import annotations
import asyncio
from datetime import datetime
from typing import Mapping
from zoneinfo import ZoneInfo
from services.trading.bplus.work15.ls_broker_read_adapter import summarize_broker_read
from services.trading.bplus.work15.ls_demo_sdk_adapter import LSDEMOAdapter
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal
from services.trading.bplus.work15.ls_broker_tc_recovery import TCReceiptStore
from services.trading.bplus.work15.ls_p1_private_authority import analyze
from services.trading.bplus.work15.ls_tc_position_projection import inspect_execution_link

TRS=("CIDBQ01500","CIDBQ03000","CIDBQ01800","CIDBQ02400")
def account_blocks(contract,date):
    from programgarden_finance.ls.overseas_futureoption.accno.CIDBQ01500.blocks import CIDBQ01500InBlock1
    from programgarden_finance.ls.overseas_futureoption.accno.CIDBQ03000.blocks import CIDBQ03000InBlock1
    from scripts.work15_readonly_orders_fills import blocks
    from datetime import datetime as dt
    dt.strptime(date,"%Y%m%d")
    import re
    if not re.fullmatch(r"MNQ[HMUZ][0-9]{2}",contract):raise ValueError("INVALID_CONTRACT")
    return {"CIDBQ01500":CIDBQ01500InBlock1(QryDt=date),
            "CIDBQ03000":CIDBQ03000InBlock1(TrdDt=date),**blocks(contract,date)}
async def gather(session,contract,date,seconds,journal,block_factory=account_blocks):
    b=block_factory(contract,date)
    tc_store=TCReceiptStore(journal)
    adapter=LSDEMOAdapter(journal,session,event_sink=tc_store.capture)
    tc_task=asyncio.create_task(adapter.observe_tc(seconds=seconds))
    results={}
    private_reads={}
    for tr in TRS:
        try:
            req=getattr(session.overseas_futureoption().accno(),tr)(b[tr])
            reply=await asyncio.wait_for(req.req_async(),timeout=65)
            raw=reply.model_dump(mode="python") if hasattr(reply,"model_dump") else reply
            results[tr]=summarize_broker_read(tr,raw)
            private_reads[tr]=raw
        except Exception as exc:
            results[tr]={"tr":tr,"status":"READ_FAILED","error_class":type(exc).__name__,
                         "broker_specific_read_verified":False}
        await asyncio.sleep(1)
    try:tc=await asyncio.wait_for(tc_task,timeout=seconds+20)
    except Exception as exc:
        tc={"status":"TC_OBSERVATION_FAILED","error_class":type(exc).__name__,
            "counts":{"TC1":0,"TC2":0,"TC3":0}}
    evidence=analyze(private_reads,journal)
    fills=private_reads.get("CIDBQ02400",{}).get("block2",[])
    tc_fill_reconcile=tc_store.reconcile_fill_ids(fills,
       broker_read_verified=bool(results.get("CIDBQ02400",{}).get("broker_specific_read_verified")))
    projection=inspect_execution_link(
        journal, fills,
        fill_pages_attested=False,
        positions_attested=False,
        position_equality_attested=False,
    )
    unknown=journal.state()["unknown_count"]
    return {"status":"WORK15_P1_P2_REAL_READ_ONLY_BATCH",
            "tr_results":results,"tc":tc,"unknown_command_count":unknown,
            "tc_durable_evidence":tc_store.summary(),
            "tc_broker_fill_reconciliation":tc_fill_reconcile,
            "tc_order_position_projection":projection,
            "broker_evidence_analysis":evidence,
            "broker_account_reconciled":False,
            "reason":"BROKER_IDENTITY_PAGINATION_AND_AUTHORITATIVE_EVIDENCE_NOT_YET_ATTESTED",
            "recovery_state":"MANUAL_BROKER_RECONCILIATION_REQUIRED" if unknown else "NO_UNCERTAIN_COMMAND_IN_THIS_JOURNAL",
            "orders_sent":0,"execution_permitted":False}
