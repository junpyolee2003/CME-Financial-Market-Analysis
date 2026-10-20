"""Private LS overseas-futures TC receipt and broker-order recovery evidence.

Persists only order, fill and timing metadata in the protected DEMO journal.
No credentials, accounts, raw frames, trading calls, or order permissions.
"""
from __future__ import annotations
import hashlib,json,re
from dataclasses import dataclass

class TCReceiptBlocked(ValueError):pass

@dataclass(frozen=True)
class TCReceipt:
    channel:str
    order_no:str
    contract:str
    event_key:str
    fill_no:str
    fill_qty:int
    event_time:str
    digest:str

def parse_tc(channel,response):
    if channel not in ("TC1","TC2","TC3"):
        raise TCReceiptBlocked("UNSUPPORTED_TC_CHANNEL")
    body=getattr(response,"body",None)
    if body is None:raise TCReceiptBlocked("TC_BODY_MISSING")
    order_no=str(getattr(body,"ordr_no","") or "").strip()
    contract=str(getattr(body,"is_cd","") or "").strip()
    if not order_no or not re.fullmatch(r"MNQ[HMUZ][0-9]{2}",contract):
        raise TCReceiptBlocked("TC_ORDER_OR_CONTRACT_INVALID")
    time=str(getattr(body,"ccls_tm","") or "") if channel=="TC3" else str(getattr(body,"ordr_tm","") or "")
    if not time:raise TCReceiptBlocked("TC_EVENT_TIME_MISSING")
    fill_no=str(getattr(body,"ccls_no","") or "") if channel=="TC3" else ""
    qty=0
    if channel=="TC3":
        try:qty=int(str(getattr(body,"ccls_q","")))
        except (TypeError,ValueError) as exc:raise TCReceiptBlocked("INVALID_FILL_QUANTITY") from exc
        if not fill_no or qty<=0:raise TCReceiptBlocked("INVALID_EXECUTION_ID_OR_QTY")
    key_components=[channel,order_no,contract,time,fill_no,
       str(getattr(body,"ordr_ccd","") or ""),
       str(getattr(body,"cnfr_q","") or ""),
       str(getattr(body,"rfsl_cd","") or "")]
    event_key=":".join([channel,order_no,fill_no] if channel=="TC3" else key_components)
    date=str(getattr(body,'ccls_dt' if channel=='TC3' else 'ordr_dt','') or '')
    if re.fullmatch(r'\d{8}',date):event_key=date+':'+event_key
    digest=hashlib.sha256(json.dumps(
        [event_key,qty,time,str(getattr(body,"ccls_prc","") or ""),
         str(getattr(body,"ordr_q","") or "")],
        separators=(",",":")).encode()).hexdigest()
    return TCReceipt(channel,order_no,contract,event_key,fill_no,qty,time,digest)

class TCReceiptStore:
    def __init__(self,journal):
        self.journal=journal
        self.db=journal.db
        self.db.execute("""CREATE TABLE IF NOT EXISTS work15_tc_receipts(
            event_key TEXT PRIMARY KEY,digest TEXT NOT NULL,
            channel TEXT NOT NULL,order_no TEXT NOT NULL,contract TEXT NOT NULL,
            fill_no TEXT NOT NULL,fill_qty INTEGER NOT NULL,event_time TEXT NOT NULL)""")
    def capture(self,channel,response):
        receipt=parse_tc(channel,response)
        old=self.db.execute(
            "SELECT digest FROM work15_tc_receipts WHERE event_key=?",
            (receipt.event_key,)).fetchone()
        if old:
            if old[0]!=receipt.digest:
                # Persist kill outside any transaction that could be rolled back.
                self.journal.latch()
                raise TCReceiptBlocked("TC_REPLAY_CONFLICT_KILL")
            return False
        try:
            with self.db:
                self.db.execute("INSERT INTO work15_tc_receipts VALUES(?,?,?,?,?,?,?,?)",
                    (receipt.event_key,receipt.digest,receipt.channel,
                     receipt.order_no,receipt.contract,receipt.fill_no,
                     receipt.fill_qty,receipt.event_time))
        except Exception:
            self.journal.latch()
            raise TCReceiptBlocked("TC_RECEIPT_WRITE_CONFLICT") from None
        return True
    def summary(self):
        counts=dict(self.db.execute(
            "SELECT channel,COUNT(*) FROM work15_tc_receipts GROUP BY channel"))
        return {"status":"TC_METADATA_PERSISTED",
                "counts":{t:counts.get(t,0) for t in ("TC1","TC2","TC3")},
                "real_broker_reconciliation_attested":False,
                "orders_sent_by_store":0,"execution_permitted":False}
    def reconcile_fill_ids(self,broker_fill_rows,*,broker_read_verified=False):
        if broker_read_verified is not True or not isinstance(broker_fill_rows,list):
            return {"status":"BLOCKED","reason":"BROKER_FILL_AUTHORITY_REQUIRED"}
        stored=list(self.db.execute(
              "SELECT fill_no,fill_qty FROM work15_tc_receipts WHERE channel='TC3'"))
        if any(not a for a,b in stored) or len({a for a,b in stored})!=len(stored):
            return {"status":"BLOCKED","reason":"DUPLICATE_TC_FILL_IDS"}
        ours=dict(stored)
        remote={}
        for item in broker_fill_rows:
            if hasattr(item,"model_dump"):item=item.model_dump(mode="python")
            if not isinstance(item,dict):
                return {"status":"BLOCKED","reason":"INVALID_BROKER_FILL_ROW"}
            no=str(item.get("OvrsFutsExecNo","") or "")
            try:qty=int(item.get("ExecQty",-1))
            except (ValueError,TypeError):
                return {"status":"BLOCKED","reason":"INVALID_BROKER_FILL_QUANTITY"}
            if not no or qty<=0 or no in remote:
                return {"status":"BLOCKED","reason":"DUPLICATE_OR_INVALID_BROKER_FILL"}
            remote[no]=qty
        if ours==remote:
            return {"status":"TC_BROKER_FILLS_AGREE_RESEARCH_ONLY",
                    "reason":None,"tc_fill_count":len(ours),
                    "rest_fill_count":len(remote),
                    "orders_sent_by_store":0,"execution_permitted":False}
        # Do not expose raw broker execution IDs. Distinguish missing IDs
        # from different quantities for the same IDs, without weakening the
        # strict reconciliation required before entry authorization.
        tc_only=ours.keys()-remote.keys()
        rest_only=remote.keys()-ours.keys()
        shared=ours.keys()&remote.keys()
        differing_qty=sum(ours[k]!=remote[k] for k in shared)
        return {"status":"BLOCKED",
                "reason":"TC_FILL_AND_BROKER_FILL_MISMATCH",
                "tc_fill_count":len(ours),"rest_fill_count":len(remote),
                "tc_only_execution_count":len(tc_only),
                "rest_only_execution_count":len(rest_only),
                "shared_execution_count":len(shared),
                "quantity_mismatch_count":differing_qty,
                "tc_total_quantity":sum(ours.values()),
                "rest_total_quantity":sum(remote.values()),
                "execution_id_format_or_scope_needs_review":bool(
                    tc_only or rest_only),
                "orders_sent_by_store":0,"execution_permitted":False}

