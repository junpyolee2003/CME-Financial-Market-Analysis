"""Work15 P1/P2 integration contract: broker read gating and non-transmitting order outbox.

This adapter NEVER imports LS or exposes new/amend/cancel HTTP transport.
The user-confirmed MNQ contest entitlement is not re-litigated here.
Current position/order/fill reconciliation and risk must still be observed.
"""
from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
from typing import Mapping
import json

from .ls_broker_read_adapter import reconciliation_preflight
from .ls_offline_execution import OfflineExecution, SimulationBlocked, ReconciliationBlocked, reconcile
from .ls_order_boundary import BrokerEvidence, evaluate

class ActivationBlocked(PermissionError):pass

@dataclass(frozen=True)
class Intent:
    signal_id:str
    contract:str
    side:str
    quantity:int

class ResearchToDemoBoundary:
    """Deterministic dry-run orchestration: no raw broker fields leave this module."""
    def __init__(self):
        self.sim=OfflineExecution()
        self.sim.kill=True
        self.intent_hashes={}
        self.audit=[]

    def preview(self, intent:Intent, evidence:BrokerEvidence|None=None)->dict:
        side={"BUY":"LONG","SELL":"SHORT"}.get(intent.side,"INVALID")
        result=evaluate({"source":"FROZEN_WORK14_PRICE_SHADOW",
          "execution_permitted":False,"contract":intent.contract,
          "side":side,"signal_id":intent.signal_id},evidence)
        blockers=list(result["blockers"])
        if type(intent.quantity) is not int or intent.quantity!=1:
            blockers.append("QUANTITY_NOT_ONE_CONTRACT")
        if self.sim.kill:
            blockers.append("KILL_LATCHED")
        return {"status":"RESEARCH_INTENT_DRY_RUN_ONLY","blockers":blockers,
                "orders_sent":0,"execution_permitted":False,
                "broker_transport_implemented":False}

    def stage(self,intent:Intent)->dict:
        """Record a unique instruction fingerprint, never a broker order request."""
        if not isinstance(intent.signal_id,str) or len(intent.signal_id)<16:
            raise ActivationBlocked("INVALID_SIGNAL_ID")
        if intent.side not in ("BUY","SELL") or intent.contract not in (
                "MNQZ26","MNQH27","MNQM27","MNQU27") or type(intent.quantity) is not int or intent.quantity!=1:
            raise ActivationBlocked("INVALID_INTENT")
        fp=sha256(json.dumps([intent.contract,intent.side,intent.quantity],
                             separators=(",",":")).encode()).hexdigest()
        old=self.intent_hashes.get(intent.signal_id)
        if old is not None and old!=fp:
            self.sim.kill=True
            raise ActivationBlocked("SIGNAL_ID_PAYLOAD_CONFLICT")
        self.intent_hashes[intent.signal_id]=fp
        # Digest only; never write account numbers, keys or trade instructions to log.
        self.audit.append({"seq":len(self.audit)+1,
            "signal_digest":sha256(intent.signal_id.encode()).hexdigest()[:20],
            "state":"DRAFT_NOT_SENT"})
        return {"status":"DRAFT_NOT_SENT","duplicate":old is not None,
                "orders_sent":0,"execution_permitted":False}

    def reconcile_readonly(self, responses:Mapping, broker_snapshot:Mapping|None,
                           local_snapshot:Mapping|None)->dict:
        preflight=reconciliation_preflight(responses)
        if preflight["blockers"]:
            return {"status":"BROKER_RECONCILIATION_BLOCKED",
                    "blockers":preflight["blockers"],
                    "orders_sent":0,"execution_permitted":False}
        # Metadata responses alone cannot be upgraded to verified raw rows.
        if broker_snapshot is None or local_snapshot is None:
            return {"status":"BROKER_RECONCILIATION_BLOCKED",
                    "blockers":["BROKER_AUTHORITY_SNAPSHOT_MISSING"],
                    "orders_sent":0,"execution_permitted":False}
        try:
            result=reconcile(broker_snapshot,local_snapshot)
        except (ReconciliationBlocked,ValueError,TypeError,KeyError):
            return {"status":"BROKER_RECONCILIATION_BLOCKED",
                    "blockers":["BROKER_AND_LOCAL_LEDGER_MISMATCH"],
                    "orders_sent":0,"execution_permitted":False}
        return {"status":result["status"],"orders_sent":0,"execution_permitted":False,
                "does_not_authorize_orders":True}

    @staticmethod
    def send(*args,**kwargs):
        raise ActivationBlocked("NO_LS_ORDER_TRANSPORT_ATTACHED")
    amend=send
    cancel=send
