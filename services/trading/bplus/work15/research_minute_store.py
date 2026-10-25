"""Isolated research-only OHLCV receipt store. Never certifies LS price or orders."""
import json
import os
import sqlite3
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[4] / "data/runtime/competition2026/work15_research_minutes.sqlite"


def stage(candidate, *, path=DEFAULT_PATH):
    if candidate.get("status") != "UNCERTIFIED_CANDIDATE":
        return {"status": "RESEARCH_MINUTE_REJECTED", "execution_permitted": False}
    if candidate.get("contract") != "MNQZ26":
        return {"status": "RESEARCH_MINUTE_REJECTED", "execution_permitted": False}
    payload = {k: candidate[k] for k in (
        "contract", "start_at", "end_at", "open", "high", "low", "close", "volume"
    )}
    payload.update(source="OVC_KST_CLOCK_RESEARCH_ONLY",
                   provider_clock_verified=False,
                   roll_verified=False, execution_permitted=False)
    key = payload["contract"] + ":" + payload["start_at"]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS research_minute (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        previous = db.execute("SELECT payload FROM research_minute WHERE id=?", (key,)).fetchone()
        body = json.dumps(payload, sort_keys=True, allow_nan=False)
        if previous and previous[0] != body:
            return {"status": "RESEARCH_MINUTE_CONFLICT", "execution_permitted": False}
        if not previous:
            db.execute("INSERT INTO research_minute (id,payload) VALUES (?,?)", (key,body))
    os.chmod(path,0o600)
    return {"status": "RESEARCH_MINUTE_STORED", "duplicate":bool(previous),
            "start_at":payload["start_at"], "execution_permitted":False}
