"""Durable, non-executable market crosscheck evidence staging.

Stage OVC/o3103 matches for later review; never turn 'MATCHED_RESEARCH_ONLY'
into a certified Work15 BarObservation. Atomic write, no network/order requests.
"""
from __future__ import annotations
import hashlib,json,os,sqlite3
from pathlib import Path

# Receiver and API must resolve the same location, even with different cwd or
# inference ledger paths. An explicit shared deployment setting may override it.
DEFAULT_PATH=Path(os.environ.get("WORK15_MARKET_EVIDENCE_DB",str(
    Path(__file__).resolve().parents[4]/"data/runtime/competition2026/work15_mnq_market_evidence.sqlite")))

def stage_market_match(candidate,checked,*,path=DEFAULT_PATH):
    if (not isinstance(candidate,dict) or not isinstance(checked,dict)
        or checked.get("status")!="MATCHED_RESEARCH_ONLY"
        or checked.get("execution_permitted") is not False
        or checked.get("provider_clock_verified") is not False
        or checked.get("roll_verified") is not False
        or checked.get("contract")!=candidate.get("contract")
        or candidate.get("status")!="UNCERTIFIED_CANDIDATE"):
        return {"status":"BLOCKED_UNVERIFIED_MARKET_EVIDENCE",
                "execution_permitted":False}
    key=":".join((str(checked["contract"]),str(checked["bar_close_time_utc"])))
    payload={k:candidate.get(k) for k in ("contract","start_at","end_at","open","high","low","close","volume")}
    data=json.dumps(payload,sort_keys=True,separators=(",",":"),allow_nan=False)
    digest=hashlib.sha256(data.encode()).hexdigest()
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    db=sqlite3.connect(path,timeout=10)
    try:
        os.chmod(path,0o600)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE IF NOT EXISTS matched_bar (id TEXT PRIMARY KEY,digest TEXT NOT NULL,raw TEXT NOT NULL)")
        old=db.execute("SELECT digest FROM matched_bar WHERE id=?",(key,)).fetchone()
        if old and old[0]!=digest:
            raise ValueError("MARKET_EVIDENCE_CONFLICT")
        if not old:
            with db:
                db.execute("INSERT INTO matched_bar VALUES(?,?,?)",(key,digest,data))
        return {"status":"RESEARCH_MARKET_MATCH_STAGED","duplicate":bool(old),
                "execution_permitted":False}
    finally:
        db.close()

