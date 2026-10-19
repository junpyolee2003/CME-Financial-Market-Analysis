"""Read-only broker order/fill inspection for MNQ demo; never transmits orders.

Only approved account inquiry transaction IDs CIDBQ01800/CIDBQ02400.
No account, cash, order ID, broker message, or response payload is printed.
No broker result is interpreted as authorization to trade.
"""
import argparse, asyncio, importlib, json, re
from datetime import datetime
from zoneinfo import ZoneInfo
from services.trading.ls_auth_probe import read_demo_credentials
from services.trading.bplus.work15.ls_broker_read_adapter import summarize_broker_read

ALLOWED=("CIDBQ01800","CIDBQ02400")

def classify_no_data(tr, raw):
    """Reuse SDK's own classifier; do not print message or silently certify flat."""
    from programgarden_finance.ls.overseas_futureoption.extension.tracker import is_no_data_response
    if not isinstance(raw,dict):
        return {"sdk_no_data_pattern_match":False,"classification":"INVALID_RESPONSE"}
    code=raw.get("rsp_cd")
    msg=raw.get("rsp_msg")
    matches=bool(is_no_data_response(code if isinstance(code,str) else "",
                                     msg if isinstance(msg,str) else ""))
    return {"sdk_no_data_pattern_match":matches,
            "classification":"SDK_MESSAGE_MATCH_ONLY_NOT_ACCOUNT_ATTESTED" if matches
            else "UNRESOLVED_00707_OR_OTHER_CODE"}


def blocks(contract, query_date):
    if not re.fullmatch(r"MNQ[HMUZ][0-9]{2}",contract):
        raise ValueError("INVALID_MNQ_CONTRACT")
    datetime.strptime(query_date,"%Y%m%d")
    b={}
    for tr in ALLOWED:
        mod=importlib.import_module(f"programgarden_finance.ls.overseas_futureoption.accno.{tr}.blocks")
        cls=getattr(mod,tr+"InBlock1")
        if tr=="CIDBQ01800":
            b[tr]=cls(IsuCodeVal=contract,OrdDt=query_date,OrdStatCode="0",
                     BnsTpCode="0",QryTpCode="1",OrdPtnCode="00",OvrsDrvtFnoTpCode="F")
        else:
            # Explicit historical date: paper same-day date behavior is not attested.
            b[tr]=cls(IsuCodeVal=contract,QrySrtDt=query_date,QryEndDt=query_date,
                     ThdayTpCode="0",OrdStatCode="0",BnsTpCode="0",QryTpCode="1",
                     OrdPtnCode="00",OvrsDrvtFnoTpCode="F")
    return b

async def read(contract,query_date):
    bs=blocks(contract,query_date)
    key,secret=read_demo_credentials()
    if not key or not secret:raise ValueError("DEMO_CREDENTIALS_MISSING")
    from programgarden_finance import LS
    session=LS()
    await asyncio.wait_for(session.async_login(appkey=key,appsecretkey=secret,paper_trading=True),timeout=30)
    out=[]
    for tr in ALLOWED:
        try:
            r=await asyncio.wait_for(getattr(session.overseas_futureoption().accno(),tr)(bs[tr]).req_async(),timeout=65)
            d=r.model_dump(mode="python") if hasattr(r,"model_dump") else r
            summary=summarize_broker_read(tr,d)
            summary.update(classify_no_data(tr,d))
            out.append(summary)
        except Exception as e:
            out.append({"tr":tr,"status":"READ_FAILED","error_class":type(e).__name__,
                        "broker_specific_read_verified":False})
        await asyncio.sleep(1)
    return {"status":"MNQ_READONLY_ORDER_FILL_RESULT","results":out,
            "authoritative_reconciliation_ready":False,"orders_sent":0,"execution_permitted":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--contract",default="MNQZ26")
    p.add_argument("--date",default=datetime.now(ZoneInfo("America/Chicago")).strftime("%Y%m%d"))
    args=p.parse_args()
    try: result=asyncio.run(read(args.contract,args.date))
    except Exception as e:result={"status":"BLOCKED","error_class":type(e).__name__,
                                "orders_sent":0,"execution_permitted":False}
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
