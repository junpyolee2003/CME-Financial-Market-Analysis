"""Read-only LS DEMO o3103 -> private, unverified Work14 SHADOW snapshot.

No Work15 production observations, ProgramGarden writes, brokerage orders,
model fitting or staging/ledger mutations. Output is a separate local JSON.
"""
import argparse
import json
import os
from pathlib import Path
import tempfile
import time
from datetime import datetime,timezone
import httpx
from services.trading.ls_mnq_history import fetch_page,HistoryError,DEFAULT_ARCHIVE
from services.trading.ls_mnq_ws_probe import read_demo_credentials,read_demo_token
from services.trading.bplus.work15.rest_stability import chart_time,normalize
from scripts.work15_model_compatibility import run as predict

DEFAULT_REPORT=Path("data/runtime/competition2026/work15_research_shadow.json")
def utcnow():
    return datetime.now(timezone.utc)

def closed_unchanged(first,second,first_at,second_at):
    """Only include already mature rows observed identically on both reads."""
    if first_at.tzinfo is None or second_at.tzinfo is None:
        raise ValueError("CLOCK_REQUIRED")
    if not 10 <= (second_at-first_at).total_seconds() <= 60:
        raise ValueError("REREAD_SPACING_REQUIRED")
    a,b=normalize(first),normalize(second)
    included=[]
    for row in first:
        end=chart_time(row)
        if (first_at-end).total_seconds()<20:
            continue
        if (second_at-end).total_seconds()>12000:
            continue
        if end not in b or a[end]!=b[end]:
            raise ValueError("UNSTABLE_OR_MISSING_RECENT_CHART_BAR")
        included.append(row)
    if not included:raise ValueError("NO_STABLE_COMPLETED_CHART")
    return included

def research_cycle(token,root,archive=DEFAULT_ARCHIVE,*,client_factory=httpx.Client,
                   sleep=time.sleep,clock=utcnow):
    with client_factory(timeout=15,follow_redirects=False,trust_env=False) as client:
        first=fetch_page(client,token,"MNQZ26",None,"",180)["rows"]
        first_at=clock()
        sleep(15)
        second=fetch_page(client,token,"MNQZ26",None,"",180)["rows"]
        second_at=clock()
    fresh=closed_unchanged(first,second,first_at,second_at)
    out=predict(archive,root,predict_research=True,fresh_rows=fresh,asof=second_at)
    out["observed_at_utc"]=second_at.isoformat()
    out["stable_reread_bars"]=len(fresh)
    out["research_only"]=True
    out["execution_permitted"]=False
    out["production_ready"]=False
    out["provider_clock_verified"]=False
    out["roll_verified"]=False
    return out

def publish(report,path):
    """Atomic, owner-only independent snapshot; never touch Work15 ledger."""
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix=".work15-research-",dir=str(path.parent))
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(report,f,ensure_ascii=False,allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(name,0o600)
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--model-root",required=True)
    p.add_argument("--archive",default=str(DEFAULT_ARCHIVE))
    p.add_argument("--report",default=str(DEFAULT_REPORT))
    p.add_argument("--loop",action="store_true")
    a=p.parse_args()
    try:
        key,secret=read_demo_credentials()
        token=read_demo_token(key,secret)
        if not token:raise ValueError("DEMO_TOKEN_MISSING")
    except (ValueError,TypeError,KeyError):
        print(json.dumps({"status":"BLOCKED","reason":"DEMO_AUTH_UNAVAILABLE","execution_permitted":False}))
        return 1
    while True:
        begun=time.monotonic()
        try:
            report=research_cycle(token,a.model_root,a.archive)
        except (HistoryError,httpx.HTTPError,ValueError,KeyError,TypeError,sqlite3.DatabaseError) as exc:
            report={"status":"BLOCKED","reason":"RESEARCH_CYCLE_FAILED",
                    "error_class":type(exc).__name__,"execution_permitted":False,
                    "model_inference_executed":False,"production_ready":False}
        publish(report,a.report)
        print(json.dumps({k:report.get(k) for k in (
            "status","reason","research_prediction","stable_reread_bars",
            "observed_at_utc","execution_permitted")},ensure_ascii=False),flush=True)
        if not a.loop:
            return 0 if report.get("status")=="MODEL_INPUT_COMPATIBILITY_AUDITED" else 1
        time.sleep(max(1,60-(time.monotonic()-begun)))
if __name__=="__main__":
    import sqlite3
    raise SystemExit(main())
