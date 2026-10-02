"""Normalized live quote schema and freshness classification."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd


REALTIME_CLAIMS = {"REALTIME_ENTITLED", "DELAYED", "AUXILIARY", "EOD", "UNKNOWN"}
QUOTE_COLUMNS = [
    "symbol", "asset_type", "price", "previous_close", "change", "change_pct",
    "source", "source_role", "source_timestamp", "received_at", "age_seconds",
    "freshness_status", "realtime_claim",
]


def normalize_quote(
    *,
    symbol: str,
    asset_type: str,
    price: float,
    previous_close: float | None,
    source: str,
    source_role: str,
    source_timestamp: Any,
    received_at: Any | None = None,
    realtime_claim: str,
    stale_after_seconds: int,
) -> dict[str, Any]:
    if realtime_claim not in REALTIME_CLAIMS:
        raise ValueError(f"invalid realtime_claim: {realtime_claim}")
    source_time = pd.Timestamp(source_timestamp)
    if source_time.tzinfo is None:
        source_time = source_time.tz_localize("UTC")
    else:
        source_time = source_time.tz_convert("UTC")
    received = pd.Timestamp(received_at or datetime.now(timezone.utc))
    if received.tzinfo is None:
        received = received.tz_localize("UTC")
    else:
        received = received.tz_convert("UTC")
    age = max(0.0, float((received - source_time).total_seconds()))
    prior = float(previous_close) if previous_close is not None else None
    change = float(price) - prior if prior not in (None, 0) else None
    change_pct = change / prior if change is not None and prior else None
    return {
        "symbol": symbol,
        "asset_type": asset_type,
        "price": float(price),
        "previous_close": prior,
        "change": change,
        "change_pct": change_pct,
        "source": source,
        "source_role": source_role,
        "source_timestamp": source_time.isoformat(),
        "received_at": received.isoformat(),
        "age_seconds": age,
        "freshness_status": "FRESH" if age <= stale_after_seconds else "STALE",
        "realtime_claim": realtime_claim,
    }
