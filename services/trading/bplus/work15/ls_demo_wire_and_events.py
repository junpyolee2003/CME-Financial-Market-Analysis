"""P1/P2 LS DEMO wire-contract adapter and event-reconciliation gate (OFFLINE).

Maps explicit operator/SDK-confirmed fields into SDK request block instances,
but NEVER creates an LS session or calls req_async. There is intentionally no
network, no executable transport and no order-enabled configuration.
TC1/TC2/TC3 mapping is a caller-supplied attested normalized event schema, NOT
a claim that the raw LS event fields have already been mapped or subscribed.
"""
from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
import importlib
import json
import re
from typing import Mapping

TR_FIELDS={
 "CIDBT00100":frozenset(("OrdDt","IsuCodeVal","FutsOrdTpCode","BnsTpCode",
                         "AbrdFutsOrdPtnCode","OvrsDrvtOrdPrc","CndiOrdPrc","OrdQty")),
 "CIDBT00900":frozenset(("OrdDt","OvrsFutsOrgOrdNo","IsuCodeVal","FutsOrdTpCode",
                         "BnsTpCode","FutsOrdPtnCode","OvrsDrvtOrdPrc","CndiOrdPrc","OrdQty")),
 "CIDBT01000":frozenset(("OrdDt","IsuCodeVal","OvrsFutsOrgOrdNo","FutsOrdTpCode")),
}
class BrokerContractBlocked(ValueError):pass

def build_sdk_block(tr:str, validated_fields:Mapping, *, importer=importlib.import_module):
    """Return an unsubmitted SDK input model, never a request/session.

    Reject unknown and underspecified fields. The caller must supply broker-
    attested enums/prices/dates; this function deliberately guesses no values.
    """
    if tr not in TR_FIELDS or not isinstance(validated_fields,Mapping):
        raise BrokerContractBlocked("UNSUPPORTED_ORDER_TR")
    if set(validated_fields)!=TR_FIELDS[tr]:
        raise BrokerContractBlocked("ORDER_INPUT_FIELDS_NOT_ATTESTED")
    if any(v is None or type(v) is bool or (isinstance(v,str) and not v.strip())
           for v in validated_fields.values()):
        raise BrokerContractBlocked("ORDER_VALUE_MISSING")
    if not re.fullmatch(r"MNQ[HMUZ][0-9]{2}",str(validated_fields["IsuCodeVal"])):
        raise BrokerContractBlocked("UNATTESTED_CONTRACT_FORMAT")
    if not re.fullmatch(r"[0-9]{8}",str(validated_fields["OrdDt"])):
        raise BrokerContractBlocked("INVALID_ORDER_DATE")
    if tr!="CIDBT01000":
        q=validated_fields["OrdQty"]
        if type(q) is not int or q!=1:
            raise BrokerContractBlocked("ONE_CONTRACT_ONLY")
    # Installed SDK supplies structural validation; semantic enum permission
    # is an independent operational gate that this function never asserts.
    module=None
    for namespace in ("order","ord","trade","accno"):
        try:
            module=importer(f"programgarden_finance.ls.overseas_futureoption.{namespace}.{tr}.blocks")
            break
        except ImportError:
            continue
    if module is None:raise BrokerContractBlocked("ORDER_SDK_MODEL_UNAVAILABLE")
    model=getattr(module,tr+"InBlock1",None)
    if model is None:raise BrokerContractBlocked("ORDER_SDK_INBLOCK_MISSING")
    try:
        return model(**dict(validated_fields))
    except (TypeError,ValueError) as exc:
        raise BrokerContractBlocked("SDK_ORDER_BLOCK_REJECTED") from exc

@dataclass(frozen=True)
class NormalizedEvent:
    """ATTENTION: independently normalized, not direct SDK TC wire payload."""
    channel:str
    broker_order_id:str
    client_id:str
    contract:str
    kind:str
    fill_id:str|None=None
    fill_qty:int=0

class OfflineBrokerEventLedger:
    def __init__(self):
        self.broker_to_client={}
        self.processed={}
        self.fills={}
        self.kill=True
        self.reconciliation_required=True
        self.counts={"TC1":0,"TC2":0,"TC3":0}
    def attach_order_mapping(self,broker_order_id:str,client_id:str):
        if not broker_order_id or not client_id:
            raise BrokerContractBlocked("MISSING_BROKER_ORDER_ID")
        old=self.broker_to_client.get(broker_order_id)
        if old is not None and old!=client_id:
            self.kill=True
            raise BrokerContractBlocked("BROKER_ORDER_ID_COLLISION")
        self.broker_to_client[broker_order_id]=client_id
    def ingest(self,event:NormalizedEvent,*,attested:bool=False):
        if not attested:
            raise BrokerContractBlocked("RAW_EVENT_NOT_ATTESTED")
        if event.channel not in self.counts or not event.broker_order_id or not event.client_id:
            raise BrokerContractBlocked("INVALID_EVENT")
        if not re.fullmatch(r"MNQ[HMUZ][0-9]{2}",event.contract):
            raise BrokerContractBlocked("INVALID_EVENT_CONTRACT")
        if self.broker_to_client.get(event.broker_order_id)!=event.client_id:
            self.kill=True
            raise BrokerContractBlocked("EVENT_ORDER_MAPPING_MISMATCH")
        if event.channel=="TC3":
            if event.kind!="FILL" or not event.fill_id or type(event.fill_qty) is not int or event.fill_qty<=0:
                raise BrokerContractBlocked("INVALID_FILL_EVENT")
            event_key=("TC3",event.fill_id)
        else:
            if event.fill_id is not None or event.fill_qty!=0:
                raise BrokerContractBlocked("NONFILL_EVENT_HAS_FILL")
            event_key=(event.channel,event.broker_order_id,event.kind)
        digest=sha256(json.dumps(event.__dict__,sort_keys=True).encode()).hexdigest()
        if event_key in self.processed:
            if self.processed[event_key]!=digest:
                self.kill=True
                raise BrokerContractBlocked("EVENT_REPLAY_PAYLOAD_CONFLICT")
            return {"status":"DUPLICATE_EVENT_IGNORED","execution_permitted":False}
        self.processed[event_key]=digest
        if event.channel=="TC3":
            self.fills[event.fill_id]=(event.broker_order_id,event.fill_qty)
        self.counts[event.channel]+=1
        return {"status":"EVENT_STAGED_RECONCILIATION_REQUIRED",
                "channel":event.channel,"execution_permitted":False}
    def summary(self):
        return {"status":"BROKER_EVENT_INTAKE_OFFLINE","counts":dict(self.counts),
                "mapped_orders":len(self.broker_to_client),"unique_fills":len(self.fills),
                "reconciliation_required":True,"kill":True,
                "orders_sent":0,"execution_permitted":False}
