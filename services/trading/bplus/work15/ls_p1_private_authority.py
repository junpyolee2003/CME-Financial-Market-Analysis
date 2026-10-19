"""Private in-memory P1 authoritative broker row analysis; never promotes unverified reads.

Parses SDK response fields, checks four-TR account identity agreement, row
uniqueness, pagination, and unresolved local commands. Reports metadata only.
"""
from __future__ import annotations
from collections.abc import Mapping
import hashlib
from .ls_broker_read_adapter import summarize_evidence_bundle
TRS={"CIDBQ01500":"positions","CIDBQ03000":"balance",
     "CIDBQ01800":"outstanding_orders","CIDBQ02400":"fills"}
class BrokerAuthorityError(ValueError):pass
def _as_dict(value):
    if hasattr(value,"model_dump"):return value.model_dump(mode="python")
    if isinstance(value,Mapping):return dict(value)
    raise BrokerAuthorityError("UNEXPECTED_RESPONSE_TYPE")
def analyze(reads,journal,*,account_identity_attested=False,pagination_attested=False):
    errors=[]
    if not all(k in reads for k in TRS):
        errors.append("FOUR_TR_RESPONSES_REQUIRED")
    summaries={}
    identity=[]
    seen={}
    for tr,part in TRS.items():
        if tr not in reads:
            summaries[part]={"present":False}
            continue
        raw=_as_dict(reads[tr])
        block=_as_dict(raw.get("block1")) if raw.get("block1") is not None else {}
        rows=raw.get("block2")
        if not isinstance(rows,list):
            errors.append(part.upper()+"_ROWS_MISSING")
            rows=[]
        account=block.get("AcntNo")
        if account:identity.append(str(account))
        if not raw.get("header"):errors.append(part.upper()+"_HEADER_MISSING")
        if raw.get("status_code")!=200:errors.append(part.upper()+"_HTTP_FAILED")
        if raw.get("error_msg"):errors.append(part.upper()+"_SDK_ERROR")
        ids=[]
        if tr=="CIDBQ01800":
            ids=[str(_as_dict(x).get("OvrsFutsOrdNo","")) for x in rows]
        elif tr=="CIDBQ02400":
            ids=[str(_as_dict(x).get("OvrsFutsExecNo","")) for x in rows]
        elif tr=="CIDBQ01500":
            ids=[str(_as_dict(x).get("PosNo","")) for x in rows]
        if ids and (any(not x for x in ids) or len(set(ids))!=len(ids)):
            errors.append(part.upper()+"_ROW_KEY_INVALID")
        summaries[part]={"present":True,"rows":len(rows),
                         "http_ok":raw.get("status_code")==200,
                         "response_code":str(raw.get("rsp_cd",""))[:16]}
    identity_equal=bool(identity) and len(set(identity))==1
    if not identity_equal:errors.append("BROKER_ACCOUNT_IDENTITY_UNVERIFIED")
    if not account_identity_attested:errors.append("ACCOUNT_IDENTITY_PROVENANCE_NOT_ATTESTED")
    if not pagination_attested:errors.append("PAGINATION_COMPLETENESS_NOT_ATTESTED")
    if journal.state()["unknown_count"]:errors.append("UNKNOWN_COMMANDS_REQUIRE_BROKER_RESOLUTION")
    # Even if all checks pass, a broker-to-local order/fill/position comparison
    # must occur independently before authorization. No blanket approval.
    return {"status":"P1_EVIDENCE_ANALYZED_NO_AUTHORIZATION",
            "tr_summaries":summaries,"identity_consistent":identity_equal,
            "reasons":sorted(set(errors)),"authoritative_reconciliation_complete":False,
            "orders_sent":0,"execution_permitted":False}
