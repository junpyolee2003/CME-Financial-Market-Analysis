"""Optional read-only demo FUT account check with official ProgramGarden Finance blocks.

No order facades, no trading operations, no account data in stdout.
Stops when SDK/schema or demo login is unsupported; max two account read TRs.
"""
from __future__ import annotations
import argparse,asyncio,importlib,json,inspect
from services.trading.ls_auth_probe import read_demo_credentials

TRS=("CIDBQ01500","CIDBQ03000")
def summarize(reply,tr):
    raw=reply.model_dump(mode="python") if hasattr(reply,"model_dump") else reply
    if not isinstance(raw,dict):
        return {"tr":tr,"status":"UNVERIFIED_NONOBJECT","account_read_verified":False}
    head=raw.get("response") if isinstance(raw.get("response"),dict) else raw
    code=head.get("rsp_cd",raw.get("rsp_cd"))
    # Never report account values, free-text messages, full payload or identifiers.
    blocks={}
    for k,v in raw.items():
        if "outblock" not in k.lower():continue
        if isinstance(v,list):blocks[k]={"present":True,"rows":len(v)}
        elif isinstance(v,dict):blocks[k]={"present":True,"field_count":len(v)}
        elif v is None:blocks[k]={"present":False}
        else:blocks[k]={"present":True,"type":type(v).__name__}
    # Some vendor TRs use valid non-zero response codes. Data structure alone
    # cannot prove authorization; keep verification false without TR-specific evidence.
    return {"tr":tr,"status":"RESPONSE_RECEIVED_UNVERIFIED",
            "broker_rsp_cd":str(code)[:16] if code is not None else "NOT_EXPOSED",
            "response_type":type(reply).__name__,
            "response_keys":sorted(k for k in raw if k.lower().endswith("outblock") or "outblock" in k.lower()),
            "data_blocks":blocks,"account_read_verified":False,
            "needs_tr_specific_code_attestation":True}

def load_block(tr):
    mod=importlib.import_module(f"programgarden_finance.ls.overseas_futureoption.accno.{tr}.blocks")
    cls=getattr(mod,tr+"InBlock1")
    fields=getattr(cls,"model_fields",{})
    missing=[k for k,v in fields.items() if v.is_required()]
    # Fail closed on *any* required payload (e.g., account/password).
    if missing:return None,{"status":"BLOCKED_REQUIRED_ACCOUNT_FIELDS","field_names":missing}
    return cls(),None

async def probe():
    key,secret=read_demo_credentials()
    if not key or not secret:
        return {"status":"BLOCKED_DEMO_KEYS_UNAVAILABLE","order_calls":0}
    try:
        from programgarden_finance import LS
    except ImportError:
        return {"status":"BLOCKED_FINANCE_SDK_NOT_INSTALLED","order_calls":0}
    results=[]
    blocks=[]
    for tr in TRS:
        try:
            block,error=load_block(tr)
        except (ImportError,AttributeError,TypeError,ValueError):
            return {"status":"BLOCKED_SDK_TR_SCHEMA_UNAVAILABLE","tr":tr,"order_calls":0}
        if error:return {"status":"BLOCKED_ACCOUNT_SCHEMA","tr":tr,**error,"order_calls":0}
        blocks.append(block)
    try:
        ls=LS()
        await asyncio.wait_for(ls.async_login(appkey=key,appsecretkey=secret,paper_trading=True),timeout=30)
    except Exception as e:
        return {"status":"BLOCKED_DEMO_SDK_LOGIN","reason_class":type(e).__name__,"order_calls":0}
    for tr,block in zip(TRS,blocks):
        try:
            request=getattr(ls.overseas_futureoption().accno(),tr)(block)
            response=await asyncio.wait_for(request.req_async(),timeout=65)
            results.append(summarize(response,tr))
        except Exception as e:
            results.append({"tr":tr,"status":"READ_FAILED","reason_class":type(e).__name__,"verified":False})
        if tr!=TRS[-1]:await asyncio.sleep(2)
    return {"status":"READONLY_ACCOUNT_PROBE_COMPLETED",
            "queries_attempted":len(results),"results":results,
            "orders_sent":0,"order_calls":0,"execution_permitted":False,
            "mnq_demo_order_permission_verified":False,
            "broker_clock_verified":False,"active_contract_roll_verified":False}
def main():
    print(json.dumps(asyncio.run(probe()),ensure_ascii=False,indent=2))
if __name__=="__main__":main()
