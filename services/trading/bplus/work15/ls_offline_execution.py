"""Offline LS DEMO order lifecycle simulation and broker snapshot reconciliation.

No broker SDK/HTTP, no secrets, no mutation of Work15 frozen ledger. The
simulator proves state handling, NOT entitlement or external execution.
"""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from typing import Mapping

class ReconciliationBlocked(RuntimeError):pass
class SimulationBlocked(RuntimeError):pass

def _qty(x):
    if type(x) is not int or x<0:raise ReconciliationBlocked("INVALID_INTEGER_QUANTITY")
    return x

def attest_read_snapshot(snapshot:Mapping)->dict:
    """Only broker-confirmed responses can be reconciled; never infer flat from empty 00707."""
    required=("positions","outstanding_orders","fills","balance")
    for name in required:
        part=snapshot.get(name)
        if not isinstance(part,dict) or part.get("verified") is not True:
            raise ReconciliationBlocked("UNATTESTED_"+name.upper())
        if part.get("broker_timestamp") is None:
            raise ReconciliationBlocked("MISSING_BROKER_TIMESTAMP_"+name.upper())
    pos=snapshot["positions"].get("rows")
    orders=snapshot["outstanding_orders"].get("rows")
    fills=snapshot["fills"].get("rows")
    if not all(isinstance(a,list) for a in (pos,orders,fills)):
        raise ReconciliationBlocked("INVALID_BROKER_ROWS")
    if any("contract" not in p or "quantity" not in p or _qty(p["quantity"])<0 for p in pos):
        raise ReconciliationBlocked("INVALID_POSITIONS")
    if any("client_id" not in p or "leaves_qty" not in p or _qty(p["leaves_qty"])<0 for p in orders):
        raise ReconciliationBlocked("INVALID_PENDING")
    if any("client_id" not in f or "fill_id" not in f or "quantity" not in f or _qty(f["quantity"])<1 for f in fills):
        raise ReconciliationBlocked("INVALID_FILLS")
    return {"status":"READ_SNAPSHOT_ATTESTED","positions_count":len(pos),
      "open_orders_count":len(orders),"fills_count":len(fills),"orders_sent":0}

def reconcile(snapshot:Mapping, simulated:Mapping)->dict:
    info=attest_read_snapshot(snapshot)
    orders=snapshot["outstanding_orders"]["rows"]
    positions=snapshot["positions"]["rows"]
    fills=snapshot["fills"]["rows"]
    if len({x["client_id"] for x in orders})!=len(orders):
        raise ReconciliationBlocked("DUPLICATE_BROKER_PENDING_ID")
    if len({x["contract"] for x in positions})!=len(positions):
        raise ReconciliationBlocked("DUPLICATE_BROKER_POSITION_CONTRACT")
    if len({x["fill_id"] for x in fills})!=len(fills):
        raise ReconciliationBlocked("DUPLICATE_BROKER_FILL_ID")
    broker_pending={x["client_id"]:_qty(x["leaves_qty"]) for x in orders}
    local_pending=simulated.get("pending")
    if not isinstance(local_pending,dict):raise ReconciliationBlocked("LOCAL_PENDING_MISSING")
    if broker_pending!=local_pending:raise ReconciliationBlocked("PENDING_MISMATCH")
    broker_positions={x["contract"]:_qty(x["quantity"]) for x in positions}
    if broker_positions!=simulated.get("positions"):raise ReconciliationBlocked("POSITION_MISMATCH")
    return {**info,"status":"SNAPSHOT_RECONCILED","execution_permitted":False}

@dataclass
class OfflineOrder:
    client_id:str
    contract:str
    side:str
    quantity:int
    filled:int=0
    state:str="PENDING_ACK"
    def remaining(self):return self.quantity-self.filled

class OfflineExecution:
    def __init__(self):
        self.orders={}
        self.fill_ids=set()
        self.fill_ownership={}
        self.kill=False
        self.events=[]
        self.positions={}
    def _record(self,key,kind):
        self.events.append({"sequence":len(self.events)+1,"digest":sha256((key+kind).encode()).hexdigest()[:24],"kind":kind})
    def submit(self,client_id,contract,side,quantity):
        if self.kill:raise SimulationBlocked("KILL_LATCHED")
        if not isinstance(client_id,str) or len(client_id)<16:raise SimulationBlocked("INVALID_IDEMPOTENCY_KEY")
        if client_id in self.orders:
            previous=self.orders[client_id]
            if (previous.contract,previous.side,previous.quantity)!=(contract,side,quantity):
                self.kill=True
                raise SimulationBlocked("IDEMPOTENCY_KEY_PAYLOAD_CONFLICT")
            return previous
        if contract not in ("MNQZ26","MNQH27","MNQM27","MNQU27") or side not in ("BUY","SELL") or type(quantity) is not int or quantity!=1:
            raise SimulationBlocked("INVALID_DRY_RUN_CONTRACT_OR_SIZE")
        o=OfflineOrder(client_id,contract,side,quantity)
        self.orders[client_id]=o
        self._record(client_id,"SUBMITTED_LOCAL_ONLY")
        return o
    def acknowledge(self,client_id):
        o=self.orders[client_id]
        if o.state=="PENDING_ACK":o.state="OPEN";self._record(client_id,"ACK")
        return o.state
    def fill(self,client_id,fill_id,quantity):
        o=self.orders[client_id]
        if not isinstance(fill_id,str) or not fill_id:
            raise SimulationBlocked("INVALID_FILL_ID")
        if fill_id in self.fill_ids:
            if self.fill_ownership.get(fill_id)!=(client_id,quantity):
                self.kill=True
                raise SimulationBlocked("FILL_ID_REUSE_OR_QUANTITY_CONFLICT")
            return o.filled
        if o.state not in ("OPEN","PARTIAL","CANCEL_PENDING") or type(quantity) is not int or not 0<quantity<=o.remaining():
            raise SimulationBlocked("FILL_NOT_ADMISSIBLE")
        self.fill_ids.add(fill_id)
        self.fill_ownership[fill_id]=(client_id,quantity)
        o.filled+=quantity
        o.state="FILLED" if o.remaining()==0 else ("CANCEL_PENDING" if o.state=="CANCEL_PENDING" else "PARTIAL")
        self.positions[o.contract]=self.positions.get(o.contract,0)+(quantity if o.side=="BUY" else -quantity)
        self._record(client_id+fill_id,"FILL")
        return o.filled
    def cancel(self,client_id):
        o=self.orders[client_id]
        if o.state in ("FILLED","CANCELED"):return o.state
        o.state="CANCEL_PENDING";self._record(client_id,"CANCEL_REQUEST_LOCAL_ONLY")
        return o.state
    def cancel_ack(self,client_id):
        o=self.orders[client_id]
        if o.state=="CANCEL_PENDING":o.state="CANCELED";self._record(client_id,"CANCEL_ACK")
        return o.state
    def reconnect(self):
        # Lost ACK or unknown broker outcome cannot be retried as a new order.
        self.kill=True
        for o in self.orders.values():
            if o.state in ("PENDING_ACK","OPEN","PARTIAL","CANCEL_PENDING"):
                o.state="RECONCILIATION_REQUIRED"
        self._record("reconnect","FAIL_CLOSED")
    def emergency_stop(self):
        self.kill=True
        self._record("emergency","KILL_LATCHED")
        return {"kill":True,"external_cancel_sent":False,
                "flat_verified":False,"manual_broker_action_required":True}
