"""Single-page, read-only LS DEMO NQZ26 o3103 historical-minute probe.

Only OAuth and overseas futures chart. No account/order/position calls. This
does not certify local bar timezone/close label, live data, or continuous roll.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import httpx

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from services.trading.ls_auth_probe import read_demo_credentials
from services.trading.ls_mnq_history import CHART_URL, HistoryError, _oauth, parse_page

SYMBOL="NQZ26"

def probe_nq_chart(key,secret,*,readcnt=30,client=None):
    if type(readcnt) is not int or not 1<=readcnt<=60:
        raise ValueError("BOUNDED_NQ_PAGE_REQUIRED")
    result=dict(version="s0.nq.o3103.single_page.v1",symbol=SYMBOL,
                instrument_role="NQ_CONTRACT_ANALYSIS_ONLY",
                requested_at_utc=datetime.now(timezone.utc).isoformat(),
                external_requests=0,account_requests=0,orders=0,
                continuous_series_verified=False,real_time_verified=False,
                official_bar_clock_verified=False,execution_permitted=False,
                status="BLOCKED",reason="NO_DEMO_MARKETDATA_CREDENTIALS")
    if not key or not secret:return result
    owned=client is None
    c=client or httpx.Client(timeout=15,follow_redirects=False)
    try:
        result["external_requests"]=1
        token=_oauth(c,key,secret)
        result["external_requests"]=2
        r=c.post(CHART_URL,
                 headers={"authorization":"Bearer "+token,
                          "content-type":"application/json; charset=UTF-8",
                          "tr_cd":"o3103","tr_cont":"N","tr_cont_key":""},
                 json={"o3103InBlock":{"shcode":SYMBOL,"ncnt":1,
                                       "readcnt":readcnt,"cts_date":"","cts_time":""}})
        result["response_received_at_utc"]=datetime.now(timezone.utc).isoformat()
        result["http_status"]=r.status_code
        result["response_sha256"]=sha256(r.content).hexdigest()
        if r.status_code!=200:
            result["reason"]="NQ_HISTORY_HTTP_ERROR"
            return result
        parsed=parse_page(r.json(),r.headers,SYMBOL)
        rows=parsed["rows"]
        result.update(status="HISTORICAL_NQ_PAGE_RECEIVED" if rows else "EMPTY_NQ_HISTORY_PAGE",
                      reason="PROVIDER_TIMEZONE_AND_BAR_LABEL_UNVERIFIED",
                      bar_count=len(rows),bars=rows,
                      earliest_exchange_local=(rows[0]["local_date"]+rows[0]["local_time"]) if rows else None,
                      latest_exchange_local=(rows[-1]["local_date"]+rows[-1]["local_time"]) if rows else None,
                      provider_timediff_uninterpreted=parsed["provider_timediff"],
                      more_pages_indicated=bool(parsed["next_cursor"]),
                      source_scope="SINGLE_CONTRACT_UNVERIFIED_HISTORICAL_CHART_NOT_PIT")
        return result
    except (HistoryError,httpx.HTTPError,ValueError,KeyError,TypeError):
        result["reason"]="SANITIZED_NQ_HISTORY_FAILURE"
        return result
    finally:
        if owned:c.close()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--env-file",type=Path,default=Path(".env"))
    p.add_argument("--count",type=int,default=30)
    a=p.parse_args(argv)
    key,secret=read_demo_credentials(a.env_file)
    result=probe_nq_chart(key,secret,readcnt=a.count)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(a.out,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as stream:
        json.dump(result,stream,ensure_ascii=False,indent=2,allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({k:v for k,v in result.items() if k not in ("bars",)},
                     ensure_ascii=False,sort_keys=True))
    return 0 if result["status"]=="HISTORICAL_NQ_PAGE_RECEIVED" else 1

if __name__=="__main__":
    raise SystemExit(main())
