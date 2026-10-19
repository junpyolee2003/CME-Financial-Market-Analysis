"""Fail-closed Work15 provider connectivity / intake discovery.

Does not read secret values into output, modify archives, or start collectors.
FRED API key presence alone does NOT verify point-in-time release timestamps.
"""
import argparse,json,os
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
from services.trading.bplus.work15.features import SERIES

def probe(root, *, fred_key=None, fetch=None):
    root=Path(root)
    key=fred_key if fred_key is not None else os.environ.get("FRED_API_KEY","")
    api={"provider":"FRED_ALFRED","configured":bool(key),
         "realtime_vintage_verified":False,"exact_release_clock_verified":False}
    if key:
        try:
            query=urlencode({"series_id":"CPIAUCSL","api_key":key,
               "file_type":"json","limit":1,"sort_order":"desc"})
            url="https://api.stlouisfed.org/fred/series/observations?"+query
            if fetch is None:
                def fetch(u):
                    with urlopen(Request(u,headers={"User-Agent":"Work15-Research-Check"}),timeout=15) as r:
                        return json.loads(r.read(1_000_000))
            result=fetch(url)
            api["reachable"]=isinstance(result.get("observations"),list)
            api["reason"]="VINTAGE_DATES_NOT_INTRADAY_RELEASE_RECEIPTS" if api["reachable"] else "UNEXPECTED_RESPONSE"
        except (ValueError,TypeError,KeyError,HTTPError,URLError,OSError,TimeoutError) as exc:
            api["reachable"]=False
            api["reason"]="PROVIDER_REQUEST_FAILED_"+type(exc).__name__
    else:
        api["reachable"]=False
        api["reason"]="FRED_API_KEY_NOT_IN_PROCESS_ENVIRONMENT"
    paths=[
       root/"data/runtime/competition2026/work15_macro.jsonl",
       root/"data/runtime/competition2026/work15_news.jsonl",
       root/"data/raw/alfred/release_calendar.csv",
    ]
    sources=[{"path":str(p.relative_to(root)),"exists":p.is_file(),
              "size_bytes":p.stat().st_size if p.is_file() else None} for p in paths]
    return {"status":"PROVIDER_DISCOVERY_RESEARCH_ONLY",
            "fred":api,"requested_macro_series":list(SERIES),
            "local_sources":sources,
            "news_live_provider_confirmed":False,
            "new_macro_auto_ingestion_confirmed":False,
            "new_news_auto_ingestion_confirmed":False,
            "execution_permitted":False,"model_inference_executed":False,
            "production_ready":False}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--root",default=".")
    args=ap.parse_args()
    root=Path(args.root).resolve()
    from src.operations.market_inputs import load_env_file
    if (root/".env").is_file():load_env_file(root/".env")
    print(json.dumps(probe(root),ensure_ascii=False,indent=2))
if __name__=="__main__":main()
