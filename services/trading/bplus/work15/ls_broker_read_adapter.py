"""P1: fail-closed offline adapter for LS account/order/fill response metadata.

No SDK, secrets, network or order calls. Raw account data remain in-memory;
never log or expose rows. This is an evidence gate, not an attestation.
"""
from __future__ import annotations
from collections.abc import Mapping

class BrokerReadUnverified(ValueError): pass

KNOWN={"CIDBQ01500":"positions","CIDBQ03000":"balance",
       "CIDBQ01800":"outstanding_orders","CIDBQ02400":"fills"}

def summarize_broker_read(tr:str,response:Mapping)->dict:
    if tr not in KNOWN or not isinstance(response,Mapping):
        raise BrokerReadUnverified("UNKNOWN_TR_OR_RESPONSE")
    http=response.get("status_code")
    code=response.get("rsp_cd")
    hdr=response.get("header")
    rows=response.get("block2")
    if not isinstance(hdr,Mapping):hdr={}
    result={"tr":tr,"part":KNOWN[tr],"http_ok":http==200,
            "response_code":code if isinstance(code,str) and len(code)<=16 else "INVALID",
            "header_present":bool(hdr),
            "rows_present":isinstance(rows,list),
            "row_count":len(rows) if isinstance(rows,list) else None,
            "sdk_error_present":bool(response.get("error_msg")),
            "broker_specific_read_verified":False,
            "reconcile_authorized":False}
    # Historical 00136 is supported by SDK for cash but header validity
    # and authoritative account provenance have not been demonstrated.
    if tr=="CIDBQ03000":
        result["sdk_known_cash_code"]=code in {"00000","00001","00136"}
    if tr=="CIDBQ01500" and code=="00707":
        result["empty_positions_unverified"]=True
    return result

def summarize_evidence_bundle(responses:Mapping)->dict:
    if not isinstance(responses,Mapping):
        raise BrokerReadUnverified("INVALID_BUNDLE")
    parts={}
    for tr in KNOWN:
        if tr not in responses:
            parts[KNOWN[tr]]={"status":"MISSING_READ","verified":False}
        else:
            parts[KNOWN[tr]]=summarize_broker_read(tr,responses[tr])
    return {"status":"BROKER_READS_UNATTESTED",
            "parts":parts,"authoritative_reconciliation_ready":False,
            "orders_sent":0,"execution_permitted":False}
