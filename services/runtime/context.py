"""Auxiliary daily market context; never actual CME contract quotes."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import json
from services.calendar.sources import fetch


def yahoo_context(dataset="DXY", now=None):
    if dataset != "DXY":
        raise ValueError("UNREGISTERED_AUXILIARY_DATASET")
    now = now or datetime.now(timezone.utc)
    raw = json.loads(
        fetch(
            "https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB",
            {"range": "1y", "interval": "1d"},
        )
    )
    result = raw["chart"]["result"][0]
    closes = result["indicators"]["quote"][0]["close"]
    rows = []
    today = now.astimezone(ZoneInfo("America/New_York")).date()
    for stamp, close in zip(result.get("timestamp", []), closes):
        day = (
            datetime.fromtimestamp(stamp, timezone.utc)
            .astimezone(ZoneInfo("America/New_York"))
            .date()
        )
        if close is not None and day < today:
            rows.append({"observation_date": day.isoformat(), "value": float(close)})
    if not rows:
        raise ValueError("NO_COMPLETED_DAILY_OBSERVATIONS")
    rows = sorted(
        {r["observation_date"]: r for r in rows}.values(),
        key=lambda r: r["observation_date"],
    )
    return {
        "dataset_id": dataset,
        "provider": "Yahoo",
        "source": "Yahoo Finance chart API",
        "source_role": "AUXILIARY_REFERENCE_INDEX_EOD",
        "source_timestamp": rows[-1]["observation_date"],
        "latest_observation_date": rows[-1]["observation_date"],
        "received_at": now.isoformat(),
        "retrieved_at": now.isoformat(),
        "last_successful_update": now.isoformat(),
        "observations": rows,
        "realtime_claim": False,
        "actual_contract": False,
    }
