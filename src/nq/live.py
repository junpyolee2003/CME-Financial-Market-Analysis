"""Normalized live quote schema and freshness classification."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd


REALTIME_CLAIMS = {"REALTIME_ENTITLED", "DELAYED", "AUXILIARY", "EOD", "UNKNOWN"}
FAST_MARKET_SCHEMA_VERSION = 2
FAST_MARKET_COLUMNS = [
    "schema_version", "asset", "symbol", "contract", "event_time", "received_at",
    "price", "bid", "ask", "volume", "bar_interval", "provider", "source_role",
    "source_tier", "is_realtime", "declared_delay_seconds", "observed_delay_seconds",
    "freshness_status", "entitlement_status",
]
QUOTE_COLUMNS = [
    "symbol", "asset_type", "price", "previous_close", "change", "change_pct",
    "source", "source_role", "source_timestamp", "received_at", "age_seconds",
    "freshness_status", "realtime_claim",
]


def normalize_fast_market_record(
    *,
    asset: str,
    symbol: str,
    contract: str,
    event_time: Any,
    received_at: Any,
    price: float,
    provider: str,
    source_role: str,
    source_tier: str,
    entitlement_status: str,
    declared_delay_seconds: int | None,
    stale_after_seconds: int,
    bid: float | None = None,
    ask: float | None = None,
    volume: float | None = None,
    bar_interval: str = "TICK",
    entitlement_verified: bool = False,
) -> dict[str, Any]:
    """Normalize a provider-neutral quote/bar without overstating realtime access."""

    event = pd.Timestamp(event_time)
    received = pd.Timestamp(received_at)
    event = event.tz_localize("UTC") if event.tzinfo is None else event.tz_convert("UTC")
    received = received.tz_localize("UTC") if received.tzinfo is None else received.tz_convert("UTC")
    delay = max(0.0, float((received - event).total_seconds()))
    realtime = bool(
        entitlement_verified
        and entitlement_status == "REALTIME_ENTITLED"
        and event_time is not None
        and received_at is not None
    )
    return {
        "schema_version": FAST_MARKET_SCHEMA_VERSION,
        "asset": asset, "symbol": symbol, "contract": contract,
        "event_time": event.isoformat(), "received_at": received.isoformat(),
        "price": float(price), "bid": float(bid) if bid is not None else None,
        "ask": float(ask) if ask is not None else None,
        "volume": float(volume) if volume is not None else None,
        "bar_interval": bar_interval, "provider": provider, "source_role": source_role,
        "source_tier": source_tier, "is_realtime": realtime,
        "declared_delay_seconds": declared_delay_seconds,
        "observed_delay_seconds": delay,
        "freshness_status": "FRESH" if delay <= stale_after_seconds else "STALE",
        "entitlement_status": entitlement_status if realtime or entitlement_status != "REALTIME_ENTITLED" else "UNKNOWN",
    }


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
