"""LS overseas futures paper transport *interface* and dry-run event projector.

Explicitly no SDK connection/order execution. The only supported transport
raises even when an apparently complete evidence object is supplied.
"""
from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
import json
from .ls_order_boundary import BrokerEvidence, evaluate
from .ls_offline_execution import OfflineExecution,SimulationBlocked

TR_NEW="CIDBT00100"
TR_AMEND="CIDBT00900"
TR_CANCEL="CIDBT01000"
TRS=(TR_NEW,TR_AMEND,TR_CANCEL)
class TransportBlocked(PermissionError):pass

@dataclass(frozen=True)
class PaperInstruction:
    client_id:str
    contract:str
    side:str
    quantity:int
    command:str="NEW"

class LSOfflineTransport:
    """Offline-only interface preserving broker lifecycle, not wire execution."""
    def __init__(self):
        self.engine=OfflineExecution()
        self.engine.kill=True
        self._fingerprints={}
    def inspect(self,op:PaperInstruction,evidence:BrokerEvidence|None=None)->dict:
        if op.command not in ("NEW","AMEND","CANCEL"):
            raise TransportBlocked("INVALID_OPERATION")
        if op.command=="NEW":
            side={"BUY":"LONG","SELL":"SHORT"}.get(op.side,"INVALID")
            report=evaluate({"source":"FROZEN_WORK14_PRICE_SHADOW",
                "contract":op.contract,"side":side,"signal_id":op.client_id,
                "execution_permitted":False},evidence)
        else:
            report={"blockers":["BROKER_RECONCILIATION_REQUIRED"]}
        fingerprint=sha256(json.dumps([op.command,op.contract,op.side,op.quantity],
             separators=(",",":")).encode()).hexdigest()
        old=self._fingerprints.get(op.client_id)
        if old is not None and old!=fingerprint:
            self.engine.kill=True
            raise TransportBlocked("IDEMPOTENCY_CONFLICT")
        self._fingerprints[op.client_id]=fingerprint
        return {"status":"LS_DEMO_ORDER_DRY_RUN_ONLY",
                "intended_tr":{"NEW":TR_NEW,"AMEND":TR_AMEND,"CANCEL":TR_CANCEL}[op.command],
                "blockers":report["blockers"],
                "payload_digest":fingerprint[:20],
                "orders_sent":0,"execution_permitted":False}
    def new(self,*args,**kwargs):
        raise TransportBlocked("LS_ORDER_TRANSPORT_NOT_ENABLED")
    def amend(self,*args,**kwargs):
        raise TransportBlocked("LS_AMEND_TRANSPORT_NOT_ENABLED")
    def cancel(self,*args,**kwargs):
        raise TransportBlocked("LS_CANCEL_TRANSPORT_NOT_ENABLED")
