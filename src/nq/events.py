"""Normalized earnings and official-calendar event infrastructure."""

from __future__ import annotations

from hashlib import sha256
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo

import pandas as pd


EVENT_COLUMNS = [
    "event_id", "event_category", "event_type", "symbol", "company",
    "scheduled_date", "scheduled_at", "scheduled_timezone", "scheduled_at_utc",
    "scheduled_at_kst", "time_precision", "status", "reference_period",
    "fiscal_period", "source", "source_role", "source_identifier",
    "collected_at", "available_at", "last_updated_at", "quality_status", "notes",
]
EVENT_METRIC_COLUMNS = [
    "event_id", "metric_name", "unit", "prior", "consensus", "actual",
    "revised_prior", "raw_surprise", "surprise_pct", "standardized_surprise",
    "source", "available_at", "quality_status",
]


def make_event_id(
    *,
    category: str,
    event_type: str,
    symbol: str,
    reference_period: str,
    fiscal_period: str,
    source_identifier: str,
) -> str:
    token = "|".join([category, event_type, symbol, reference_period, fiscal_period, source_identifier])
    return sha256(token.encode("utf-8")).hexdigest()[:24]


def convert_event_time(value: Any, timezone_name: str = "America/New_York") -> tuple[str, str, str]:
    parsed = pd.Timestamp(value)
    if parsed.tzinfo is None:
        parsed = parsed.tz_localize(ZoneInfo(timezone_name))
    else:
        parsed = parsed.tz_convert(ZoneInfo(timezone_name))
    utc = parsed.tz_convert(ZoneInfo("UTC"))
    kst = parsed.tz_convert(ZoneInfo("Asia/Seoul"))
    return parsed.isoformat(), utc.isoformat(), kst.isoformat()


def normalize_event(
    *,
    event_category: str,
    event_type: str,
    symbol: str = "",
    company: str = "",
    scheduled_date: str,
    time_precision: str,
    scheduled_at: str | None = None,
    scheduled_timezone: str = "America/New_York",
    status: str = "SCHEDULED",
    reference_period: str = "",
    fiscal_period: str = "",
    source: str,
    source_role: str,
    source_identifier: str,
    collected_at: str,
    available_at: str | None = None,
    last_updated_at: str | None = None,
    quality_status: str = "OK",
    notes: str = "",
) -> dict[str, Any]:
    if time_precision not in {"DATE_ONLY", "SESSION", "EXACT_TIME"}:
        raise ValueError(f"unsupported time_precision: {time_precision}")
    event_date = pd.Timestamp(scheduled_date).date().isoformat()
    local_value = utc_value = kst_value = ""
    if time_precision == "EXACT_TIME":
        if not scheduled_at:
            raise ValueError("EXACT_TIME requires scheduled_at")
        local_value, utc_value, kst_value = convert_event_time(scheduled_at, scheduled_timezone)
    elif time_precision == "SESSION":
        if scheduled_at not in {"BEFORE_MARKET", "AFTER_MARKET", "DURING_MARKET"}:
            raise ValueError("SESSION requires an explicit market session label")
        local_value = str(scheduled_at)
    event_id = make_event_id(
        category=event_category,
        event_type=event_type,
        symbol=symbol,
        reference_period=reference_period,
        fiscal_period=fiscal_period,
        source_identifier=source_identifier,
    )
    return {
        "event_id": event_id,
        "event_category": event_category,
        "event_type": event_type,
        "symbol": symbol,
        "company": company,
        "scheduled_date": event_date,
        "scheduled_at": local_value,
        "scheduled_timezone": scheduled_timezone if time_precision != "DATE_ONLY" else "",
        "scheduled_at_utc": utc_value,
        "scheduled_at_kst": kst_value,
        "time_precision": time_precision,
        "status": status,
        "reference_period": reference_period,
        "fiscal_period": fiscal_period,
        "source": source,
        "source_role": source_role,
        "source_identifier": source_identifier,
        "collected_at": collected_at,
        "available_at": available_at or collected_at,
        "last_updated_at": last_updated_at or collected_at,
        "quality_status": quality_status,
        "notes": notes,
    }


def normalize_earnings_events(rows: Iterable[Mapping[str, Any]], collected_at: str) -> pd.DataFrame:
    events: list[dict[str, Any]] = []
    for row in rows:
        symbol = str(row.get("symbol", "")).upper().strip()
        report_date = row.get("report_date")
        if not symbol or not report_date:
            continue
        session = str(row.get("session", "")).upper()
        precision = "SESSION" if session in {"BEFORE_MARKET", "AFTER_MARKET", "DURING_MARKET"} else "DATE_ONLY"
        source_identifier = str(row.get("source_identifier") or f"{symbol}:{row.get('fiscal_period', '')}")
        events.append(
            normalize_event(
                event_category="EARNINGS",
                event_type="EARNINGS_RELEASE",
                symbol=symbol,
                company=str(row.get("company", "")),
                scheduled_date=str(report_date),
                time_precision=precision,
                scheduled_at=session if precision == "SESSION" else None,
                reference_period=str(row.get("reference_period", "")),
                fiscal_period=str(row.get("fiscal_period", "")),
                source=str(row.get("source", "Alpha Vantage EARNINGS_CALENDAR")),
                source_role=str(row.get("source_role", "SECONDARY_EARNINGS_CALENDAR")),
                source_identifier=source_identifier,
                collected_at=collected_at,
                available_at=str(row.get("available_at") or collected_at),
                last_updated_at=str(row.get("last_updated_at") or collected_at),
                quality_status=str(row.get("quality_status", "OK")),
                notes=str(row.get("notes", "date-only; exact release time not supplied")),
            )
        )
    return pd.DataFrame(events, columns=EVENT_COLUMNS)


def merge_event_updates(existing: pd.DataFrame, incoming: pd.DataFrame) -> pd.DataFrame:
    if existing.empty:
        return incoming.sort_values(["scheduled_date", "event_id"]).reset_index(drop=True)
    if incoming.empty:
        return existing.copy()
    prior = existing.set_index("event_id")
    updated_rows = []
    for row in incoming.to_dict("records"):
        event_id = row["event_id"]
        if event_id in prior.index:
            old_date = str(prior.loc[event_id, "scheduled_date"])
            row["collected_at"] = prior.loc[event_id, "collected_at"]
            if old_date != str(row["scheduled_date"]):
                note = str(row.get("notes", "")).strip()
                row["notes"] = f"{note}; rescheduled from {old_date}".strip("; ")
                row["status"] = "RESCHEDULED"
        updated_rows.append(row)
    combined = pd.concat([existing, pd.DataFrame(updated_rows)], ignore_index=True)
    combined["_updated"] = pd.to_datetime(combined["last_updated_at"], errors="coerce", utc=True)
    combined = combined.sort_values(["event_id", "_updated"]).drop_duplicates("event_id", keep="last")
    return combined.drop(columns="_updated")[EVENT_COLUMNS].sort_values(["scheduled_date", "event_id"]).reset_index(drop=True)


def normalize_event_metric(
    *,
    event_id: str,
    metric_name: str,
    unit: str,
    source: str,
    available_at: str,
    prior: float | None = None,
    actual: float | None = None,
    consensus: float | None = None,
    consensus_approved: bool = False,
) -> dict[str, Any]:
    allowed_consensus = consensus if consensus_approved else None
    raw_surprise = actual - allowed_consensus if actual is not None and allowed_consensus is not None else None
    surprise_pct = raw_surprise / abs(allowed_consensus) if raw_surprise is not None and allowed_consensus not in (None, 0) else None
    return {
        "event_id": event_id,
        "metric_name": metric_name,
        "unit": unit,
        "prior": prior,
        "consensus": allowed_consensus,
        "actual": actual,
        "revised_prior": None,
        "raw_surprise": raw_surprise,
        "surprise_pct": surprise_pct,
        "standardized_surprise": None,
        "source": source,
        "available_at": available_at,
        "quality_status": "OK" if consensus_approved else "CONSENSUS_UNAVAILABLE",
    }
