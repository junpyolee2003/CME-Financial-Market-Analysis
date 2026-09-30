"""Feed a JSONL file of posts through the pipeline without Telegram (dry-run --replay)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from src.models import RawPost


def load_samples(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def to_post(row: dict) -> RawPost:
    return RawPost(channel=row["channel"], msg_id=int(row["msg_id"]),
                   posted_at=datetime.fromisoformat(row["posted_at"]).astimezone(timezone.utc),
                   received_at=datetime.now(timezone.utc), text=row["text"], via="replay")


def replay_posts(path: Path) -> list[RawPost]:
    rows = sorted(load_samples(path), key=lambda r: r["posted_at"])
    return [to_post(r) for r in rows]
