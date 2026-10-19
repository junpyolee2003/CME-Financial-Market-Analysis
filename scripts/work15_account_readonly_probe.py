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
    code=raw.get("rsp_cd")
    block1=raw.get("block1")
    block2=raw.get("block2")
    http_status=raw.get("status_code")
    # Only metadata; never output account numbers, balances or arbitrary error text.
    result={
      "tr":tr,"status":"RESPONSE_RECEIVED_UNVERIFIED",
      "http_status":http_status if type(http_status) is int else None,
      "broker_rsp_cd":str(code)[:16] if code is not None else "NOT_EXPOSED",
      "block1_present":block1 is not None,
      "block1_field_count":len(block1) if isinstance(block1,dict) else None,
      "block2_type":type(block2).__name__,
      "block2_row_count":len(block2) if isinstance(block2,list) else None,
      "broker_message_present":bool(raw.get("rsp_msg")),
      "sdk_error_present":bool(raw.get("error_msg")),
      "account_read_verified":False,
      "needs_tr_specific_code_attestation":True
    }
    return result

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
