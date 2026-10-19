"""Broker authority read reconciliation gate for Work15 LS DEMO.

No inferred flat position and no submission. P1 response metadata and verified
snapshots must BOTH pass; unresolved 00707 remains blocked.
"""
from __future__ import annotations
from typing import Mapping
from .ls_broker_read_adapter import reconciliation_preflight
from .ls_offline_execution import reconcile,ReconciliationBlocked

def reconcile_broker_and_journal(raw_response_metadata:Mapping, verified_snapshot:Mapping|None,
                                 local_snapshot:Mapping|None, journal)->dict:
    pre=reconciliation_preflight(raw_response_metadata)
    reasons=list(pre["blockers"])
    if journal.state()["unknown_count"]:
        reasons.append("UNCERTAIN_ORDER_OUTCOMES_REMAIN")
    if verified_snapshot is None or local_snapshot is None:
        reasons.append("VERIFIED_BROKER_AND_LOCAL_SNAPSHOTS_REQUIRED")
    elif not reasons:
        try:
            reconcile(verified_snapshot,local_snapshot)
        except (ReconciliationBlocked,KeyError,ValueError,TypeError):
            reasons.append("BROKER_LOCAL_LEDGER_MISMATCH")
    return {"status":"BROKER_RECONCILIATION_BLOCKED" if reasons else "BROKER_LEDGER_EQUAL_OFFLINE_ONLY",
            "reasons":reasons,"account_authorized":False,
            "orders_sent":0,"execution_permitted":False}
