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

def checkpoint(execution:OfflineExecution, risk:AccountRisk|None=None)->str:
    state={"orders":{k:asdict(v) for k,v in sorted(execution.orders.items())},
           "fill_ids":{k:list(v) for k,v in sorted(execution.fill_ownership.items())},
           "positions":execution.positions,
           "kill":execution.kill}
    if risk is not None:
        state["risk"]=risk.to_dict()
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

def restore_risk(blob:str,initial_equity:float)->AccountRisk:
    """Never recreate a clean risk state from an old unverified checkpoint."""
    envelope=json.loads(blob)
    state=envelope.get("state",{})
    raw=json.dumps(state,sort_keys=True,separators=(",",":"))
    if envelope.get("version")!=1 or sha256(raw.encode()).hexdigest()!=envelope.get("sha256"):
        raise SimulationBlocked("RISK_CHECKPOINT_HASH_MISMATCH")
    saved=state.get("risk")
    if not isinstance(saved,dict):
        raise SimulationBlocked("LEGACY_CHECKPOINT_RISK_UNRECOVERABLE")
    if saved.get("initial_equity")!=initial_equity:
        raise SimulationBlocked("RISK_INITIAL_EQUITY_MISMATCH")
    try:
        risk=AccountRisk(initial_equity)
        for field in ("state","soft_latched","hard_latched","consecutive_stops","pause_generation","last_equity"):
            setattr(risk,field,saved[field])
        if risk.state not in ("NORMAL","REDUCED","PAUSED","SOFT_PAUSE","HARD_LOCKOUT"):
            raise ValueError("INVALID_RISK_STATE")
        if type(risk.soft_latched) is not bool or type(risk.hard_latched) is not bool:
            raise ValueError("INVALID_RISK_LATCH")
        if type(risk.consecutive_stops) is not int or type(risk.pause_generation) is not int:
            raise ValueError("INVALID_RISK_COUNTS")
        if risk.consecutive_stops<0 or risk.pause_generation<0:
            raise ValueError("NEGATIVE_RISK_COUNTS")
        if risk.last_equity is not None and (not isinstance(risk.last_equity,(int,float)) or not __import__("math").isfinite(risk.last_equity)):
            raise ValueError("INVALID_RISK_EQUITY")
        if risk.hard_latched and risk.state!="HARD_LOCKOUT":
            risk.state="HARD_LOCKOUT"
        elif risk.soft_latched and risk.state not in ("SOFT_PAUSE","HARD_LOCKOUT"):
            risk.state="SOFT_PAUSE"
        return risk
    except (KeyError,TypeError,ValueError) as exc:
        raise SimulationBlocked("INVALID_STORED_RISK_STATE") from exc
