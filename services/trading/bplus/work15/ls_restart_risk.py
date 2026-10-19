"""Offline-only restart checkpoint and risk admission for Work15 MNQ simulator.

Independent state snapshot. Never reads/writes frozen model or Work15 ledger.
Never enables LS broker transport. Unknown in-flight orders require reconciliation.
"""
from __future__ import annotations
from dataclasses import asdict
from hashlib import sha256
import json
from services.trading.bplus.risk import AccountRisk
from .ls_offline_execution import OfflineExecution,OfflineOrder,SimulationBlocked

def checkpoint(execution:OfflineExecution)->str:
    state={"orders":{k:asdict(v) for k,v in sorted(execution.orders.items())},
           "fill_ids":{k:list(v) for k,v in sorted(execution.fill_ownership.items())},
           "positions":execution.positions,
           "kill":execution.kill}
    raw=json.dumps(state,sort_keys=True,separators=(",",":"))
    digest=sha256(raw.encode()).hexdigest()
    return json.dumps({"version":1,"state":state,"sha256":digest},sort_keys=True)

def restore(blob:str)->OfflineExecution:
    envelope=json.loads(blob)
    if envelope.get("version")!=1 or not isinstance(envelope.get("state"),dict):
        raise SimulationBlocked("INVALID_RESTART_FORMAT")
    state=envelope["state"]
    raw=json.dumps(state,sort_keys=True,separators=(",",":"))
    if sha256(raw.encode()).hexdigest()!=envelope.get("sha256"):
        raise SimulationBlocked("CHECKPOINT_HASH_MISMATCH")
    result=OfflineExecution()
    result.kill=True # forced operator-reviewed broker reconciliation on EVERY restart
    for key,fields in state["orders"].items():
        order=OfflineOrder(**fields)
        if key!=order.client_id or order.quantity!=1 or order.filled not in (0,1):
            raise SimulationBlocked("INVALID_CHECKPOINT_ORDER")
        if order.state not in ("FILLED","CANCELED"):
            order.state="RECONCILIATION_REQUIRED"
        result.orders[key]=order
    result.fill_ownership={k:tuple(v) for k,v in state["fill_ids"].items()}
    result.fill_ids=set(result.fill_ownership)
    result.positions=dict(state["positions"])
    result._record("restart","RESTART_KILL_AND_RECONCILE")
    return result

def risk_admission(risk:AccountRisk,equity:float)->dict:
    status=risk.mark(equity)
    return {"risk_state":status,"offline_new_order_allowed":status=="NORMAL",
            "broker_orders_allowed":False,"execution_permitted":False}
