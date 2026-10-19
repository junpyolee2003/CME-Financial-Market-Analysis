"""Work15 LS overseas futures ORDER TRANSPORT CONTRACT: offline-only.

Deliberately incapable of sending an HTTP request. Execute no real or demo
order until the broker entitlement, clock, roll, account reconciliation,
position/cancel behavior and risk admission are independently attested.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any

@dataclass(frozen=True)
class BrokerEvidence:
    demo_order_entitlement:bool=False
    official_contract:bool=False
    provider_clock:bool=False
    roll_verified:bool=False
    authoritative_positions:bool=False
    outstanding_orders_reconciled:bool=False
    fills_reconciled:bool=False
    protective_exit_verified:bool=False
    emergency_stop_verified:bool=False

REQUIRED_FIELDS=tuple(BrokerEvidence.__dataclass_fields__)

def evaluate(request:dict[str,Any],evidence:BrokerEvidence|None=None)->dict[str,Any]:
    evidence=evidence or BrokerEvidence()
    issues=[k for k in REQUIRED_FIELDS if getattr(evidence,k) is not True]
    if request.get("source")!="FROZEN_WORK14_PRICE_SHADOW":
        issues.append("UNAPPROVED_MODEL_SOURCE")
    if request.get("execution_permitted") is not False:
        issues.append("EXECUTION_MUST_REMAIN_DISABLED")
    if request.get("contract") not in ("MNQZ26","MNQH27","MNQM27","MNQU27"):
        issues.append("UNKNOWN_BROKER_LISTED_CONTRACT")
    if request.get("side") not in ("HOLD","LONG","SHORT"):
        issues.append("INVALID_SIDE")
    if not isinstance(request.get("signal_id"),str) or len(request["signal_id"])<16:
        issues.append("NO_VALID_SIGNAL_ID")
    # This is a report of *prerequisites*, never a trade authorization.
    return {"status":"BROKER_ORDER_TRANSPORT_DISABLED",
            "readiness_evidence_complete":not bool(issues),
            "blockers":issues,
            "orders_sent":0,"operational_quantity":0,
            "execution_permitted":False,
            "actual_transport_implemented":False}

def send_order(*args,**kwargs):
    raise PermissionError("LS_ORDER_TRANSPORT_NOT_APPROVED_OR_IMPLEMENTED")

def amend_order(*args,**kwargs):
    raise PermissionError("LS_ORDER_TRANSPORT_NOT_APPROVED_OR_IMPLEMENTED")

def cancel_order(*args,**kwargs):
    raise PermissionError("LS_ORDER_TRANSPORT_NOT_APPROVED_OR_IMPLEMENTED")
