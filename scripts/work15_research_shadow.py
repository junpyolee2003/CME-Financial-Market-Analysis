"""Read-only LS DEMO o3103 -> private, unverified Work14 SHADOW snapshot.

No Work15 production observations, ProgramGarden writes, brokerage orders,
model fitting or staging/ledger mutations. Output is a separate local JSON.
"""
import argparse
import hmac
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
import json
import sqlite3
import os
import re
from pathlib import Path
import tempfile
import time
from datetime import datetime,timezone
import httpx
from services.trading.ls_mnq_history import fetch_page,HistoryError,DEFAULT_ARCHIVE
from services.trading.ls_mnq_ws_probe import read_demo_credentials,read_demo_token
from services.trading.bplus.work15.rest_stability import chart_time,normalize
from scripts.work15_model_compatibility import run as predict
from services.trading.bplus.work15.boundary_reconciliation import verified_boundary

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

def bridge_to_archive(client,token,first_page,archive,*,sleep=time.sleep,max_pages=12):
    """Read-only bounded historical paging, ending at a stored label."""
    with sqlite3.connect(Path(archive).resolve().as_uri()+"?mode=ro",uri=True) as db:
        last=db.execute("SELECT local_date||local_time FROM raw_bars WHERE contract=? AND interval_minutes=1 ORDER BY local_date DESC,local_time DESC LIMIT 1",("MNQZ26",)).fetchone()
    if not last:raise ValueError("EMPTY_RESEARCH_ARCHIVE")
    last_label=last[0]
    records={}
    seen=set()
    page=first_page
    for i in range(max_pages):
        for r in page["rows"]:
            label=r["local_date"]+r["local_time"]
            if label in records and records[label]!=r:
                raise ValueError("CONFLICTING_REST_PAGES")
            records[label]=r
        if any(k<=last_label for k in records):
            return [records[k] for k in sorted(records)]
        cursor=page["next_cursor"]
        if not cursor or cursor in seen:
            raise ValueError("RESEARCH_HISTORY_CURSOR_EXHAUSTED_OR_REPEAT")
        seen.add(cursor)
        sleep(1.1)
        page=fetch_page(client,token,"MNQZ26",cursor,page["header_key"],180)
        if not page["rows"]:raise ValueError("EMPTY_RESEARCH_HISTORY_PAGE")
    raise ValueError("RESEARCH_BRIDGE_PAGE_LIMIT")


def research_cycle(token,root,archive=DEFAULT_ARCHIVE,*,client_factory=httpx.Client,
                   sleep=time.sleep,clock=utcnow):
    with client_factory(timeout=15,follow_redirects=False,trust_env=False) as client:
        first_page=fetch_page(client,token,"MNQZ26",None,"",180)
        first=first_page["rows"]
        first_at=clock()
        sleep(15)
        second=fetch_page(client,token,"MNQZ26",None,"",180)["rows"]
        second_at=clock()
        checked=closed_unchanged(first,second,first_at,second_at)
        history=bridge_to_archive(client,token,first_page,archive,sleep=sleep)
        # Re-observe the archive junction independently, not merely the newest page.
        second_history_page=fetch_page(client,token,"MNQZ26",None,"",180)
        history_second=bridge_to_archive(client,token,second_history_page,archive,sleep=sleep)
    with sqlite3.connect(Path(archive).resolve().as_uri()+"?mode=ro",uri=True) as db:
        terminal=db.execute("SELECT local_date||local_time FROM raw_bars WHERE contract=? AND interval_minutes=1 ORDER BY local_date DESC,local_time DESC LIMIT 1",("MNQZ26",)).fetchone()[0]
    corrections=verified_boundary(history,history_second,terminal_label=terminal,asof=second_at)
    # Both historical page walks must agree for all completed shared bars.
    a={r["local_date"]+r["local_time"]:r for r in history}
    b={r["local_date"]+r["local_time"]:r for r in history_second}
    # Still-forming head bars can change between reads. Older data cannot.
    mature_a={k:v for k,v in a.items() if (first_at-chart_time(v)).total_seconds()>=120}
    mature_b={k:v for k,v in b.items() if (first_at-chart_time(v)).total_seconds()>=120}
    if set(mature_a)!=set(mature_b):
        raise ValueError("HISTORICAL_REST_MATURE_PAGE_SET_CHANGED")
    for label in mature_a:
        if normalize([mature_a[label]]) != normalize([mature_b[label]]):
            raise ValueError("HISTORICAL_REST_RECHECK_DIFFERENCE")
    by_label=dict(mature_a)
    for r in checked:
        label=r["local_date"]+r["local_time"]
        if label in by_label and normalize([by_label[label]])!=normalize([r]):
            raise ValueError("RECENT_AND_HISTORY_REST_CONFLICT")
        by_label[label]=r
    combined=[by_label[k] for k in sorted(by_label)]
    mature=[r for r in combined if (second_at-chart_time(r)).total_seconds()>=20]
    out=predict(archive,root,predict_research=True,fresh_rows=mature,asof=second_at,verified_terminal=corrections)
    out["observed_at_utc"]=second_at.isoformat()
    out["stable_reread_bars"]=len(checked)
    out["in_memory_bridge_bars"]=len(mature)
    out["terminal_recheck_verified"]=True
    out["research_only"]=True
    out["execution_permitted"]=False
    out["production_ready"]=False
    out["provider_clock_verified"]=False
    out["roll_verified"]=False
    return out

def safe_failure_reason(exc):
    """Only report fixed allowlisted parser codes; no broker text or credentials."""
    if not isinstance(exc,HistoryError):
        return "NON_HISTORY_FAILURE"
    code=str(exc).strip()
    if re.fullmatch(r"[A-Z][A-Z0-9_]{2,80}",code):
        return code
    return "UNCLASSIFIED_HISTORY_ERROR"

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

def make_report_handler(report_path,token):
    # Explicitly separate this read-only endpoint from Work15 production API.
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,format,*args):
            return  # Do not log bearer tokens, paths or request headers.
        def do_GET(self):
            if self.path!="/v1/research/summary":
                self.send_error(404)
                return
            header=self.headers.get("Authorization","")
            expected="Bearer "+token
            if not hmac.compare_digest(header.encode(),expected.encode()):
                self.send_response(401)
                self.send_header("Cache-Control","no-store")
                self.end_headers()
                return
            try:
                body=Path(report_path).read_bytes()
                if len(body)>262144:raise ValueError("OVERSIZED_REPORT")
            except (OSError,ValueError):
                self.send_response(503)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type","application/json; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    return Handler

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--model-root",required=True)
    p.add_argument("--archive",default=str(DEFAULT_ARCHIVE))
    p.add_argument("--report",default=str(DEFAULT_REPORT))
    p.add_argument("--loop",action="store_true")
    p.add_argument("--serve-loopback",action="store_true",help="local-only authenticated research summary API")
    a=p.parse_args()
    if a.serve_loopback:
        token=os.environ.get("WORK15_RESEARCH_READ_TOKEN","")
        if len(token)<32 or not a.loop:
            print(json.dumps({"status":"BLOCKED","reason":"LOCAL_API_TOKEN_OR_LOOP_REQUIRED","execution_permitted":False}))
            return 1
        server=ThreadingHTTPServer(("127.0.0.1",8771),make_report_handler(a.report,token))
        Thread(target=server.serve_forever,daemon=True).start()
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
            if a.loop:
                key,secret=read_demo_credentials()
                token=read_demo_token(key,secret)
                if not token:raise ValueError("DEMO_TOKEN_RENEWAL_FAILED")
            report=research_cycle(token,a.model_root,a.archive)
        except (HistoryError,httpx.HTTPError,ValueError,KeyError,TypeError,sqlite3.DatabaseError) as exc:
            report={"status":"BLOCKED","reason":"RESEARCH_CYCLE_FAILED",
                    "error_class":type(exc).__name__,
                    "history_failure_code":safe_failure_reason(exc),
                    "execution_permitted":False,
                    "model_inference_executed":False,"production_ready":False}
        publish(report,a.report)
        print(json.dumps({k:report.get(k) for k in (
            "status","reason","overlap_checked","overlap_conflicted","first_conflicts",
            "research_prediction","prediction_diagnostics","latest_feature_time",
            "candidate_cases","compatible_cases","invalid_feature_frequency",
            "case_status_counts","m15_warmup","stable_reread_bars",
            "observed_at_utc","execution_permitted","history_failure_code","error_class")},ensure_ascii=False),flush=True)
        if not a.loop:
            return 0 if report.get("status") in ("MODEL_INPUT_COMPATIBILITY_AUDITED","WAITING_FOR_M15_WARMUP") else 1
        time.sleep(max(1,900-(time.monotonic()-begun)))
if __name__=="__main__":
    raise SystemExit(main())
