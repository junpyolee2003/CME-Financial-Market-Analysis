"""Read-only summary of the existing real OVC/o3103 matched minute evidence.
No provider certification or trading permission is inferred from a match.
"""
from __future__ import annotations
import sqlite3
from datetime import datetime,timezone
from pathlib import Path
from .market_evidence_bridge import DEFAULT_PATH

def report(path=DEFAULT_PATH,*,contract="MNQZ26",now=None):
    path=Path(path)
    if not path.is_file() or path.is_symlink():
        return {"status":"NO_MARKET_EVIDENCE","matched_minutes":0,
                "last_bar_at":None,"execution_permitted":False}
    try:
        uri="file:"+str(path.resolve())+"?mode=ro"
        with sqlite3.connect(uri,uri=True,timeout=2) as db:
            rows=db.execute("SELECT id FROM matched_bar WHERE id LIKE ? ORDER BY id DESC LIMIT 1",
                            (contract+":%",)).fetchall()
            count=db.execute("SELECT COUNT(*) FROM matched_bar WHERE id LIKE ?",
                             (contract+":%",)).fetchone()[0]
        last=rows[0][0].split(":",1)[1] if rows else None
        current=now or datetime.now(timezone.utc)
        age=None
        if last:
            at=datetime.fromisoformat(last.replace("Z","+00:00"))
            if at.tzinfo is not None:
                age=round((current-at).total_seconds())
        return {"status":"MATCHED_RESEARCH_ONLY" if count else "NO_MATCHED_BARS",
                "contract":contract,"matched_minutes":count,"last_bar_at":last,
                "last_bar_age_seconds":age,
                "certified_operational_bars":False,"execution_permitted":False}
    except (sqlite3.Error,ValueError,OSError):
        return {"status":"MARKET_EVIDENCE_UNAVAILABLE","matched_minutes":0,
                "last_bar_at":None,"execution_permitted":False}
