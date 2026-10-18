"""One-shot read-only DEMO o3103 stability probe; no orders, account operations or ledger writes."""
import time,json
from datetime import datetime,timezone
import httpx
from services.trading.ls_mnq_ws_probe import read_demo_credentials,read_demo_token
from services.trading.ls_mnq_history import fetch_page,HistoryError
from services.trading.bplus.work15.rest_stability import compare_reads

def main():
    key,secret=read_demo_credentials()
    token=read_demo_token(key,secret)
    if not token:
        print(json.dumps({"status":"BLOCKED","reason":"DEMO_OAUTH_FAILED","execution_permitted":False}))
        return 1
    try:
        with httpx.Client(timeout=12,follow_redirects=False,trust_env=False) as client:
            a=fetch_page(client,token,"MNQZ26",None,"",30)["rows"]
            first=datetime.now(timezone.utc)
            time.sleep(15)
            b=fetch_page(client,token,"MNQZ26",None,"",30)["rows"]
            second=datetime.now(timezone.utc)
        result=compare_reads(a,b,contract="MNQZ26",first_at=first,second_at=second)
        # Output only limited recent representative research data; no secret material.
        result["stable_bars"]=result.get("stable_bars",[])[-3:]
        print(json.dumps(result,ensure_ascii=False))
        return 0
    except (HistoryError,httpx.HTTPError,ValueError,TypeError):
        print(json.dumps({"status":"BLOCKED","reason":"CHART_RESEARCH_PROBE_FAILED","execution_permitted":False}))
        return 1

if __name__=="__main__":
    raise SystemExit(main())
