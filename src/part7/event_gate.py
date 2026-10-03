"""Governed event gate that never treats incomplete coverage as no event."""
from __future__ import annotations

from datetime import timedelta
import pandas as pd


def assess_event_gate(events: pd.DataFrame, runtime_date: str, window_hours: int, assets: list[str]) -> dict:
    required = {"scheduled_at", "future_date_status"}
    if events.empty or not required.issubset(events.columns):
        return _incomplete()
    scheduled = events.copy()
    scheduled["scheduled_at_parsed"] = pd.to_datetime(scheduled.scheduled_at, utc=True, errors="coerce")
    verified = scheduled[
        scheduled.scheduled_at_parsed.notna()
        & scheduled.future_date_status.astype(str).isin(["OFFICIALLY_VERIFIED", "VERIFIED_SCHEDULED"])
    ].copy()
    complete = bool(len(verified)) and not scheduled.future_date_status.astype(str).str.contains("NULL_UNLESS|INCOMPLETE", na=True).any()
    if not complete:
        return _incomplete()
    start = pd.Timestamp(runtime_date, tz="UTC")
    near = verified[verified.scheduled_at_parsed.between(start, start + timedelta(hours=window_hours))]
    if near.empty:
        return {
            "event_risk_status": "NO_VERIFIED_HIGH_IMPACT_EVENT_IN_WINDOW", "event_name": None,
            "scheduled_at": None, "scheduled_time_kst": None, "affected_assets": [],
            "event_risk_action": "NO_EVENT_GATE_FROM_COMPLETE_VERIFIED_SCHEDULE", "event_blocked": False,
        }
    row = near.sort_values("scheduled_at_parsed", kind="mergesort").iloc[0]
    return {
        "event_risk_status": "VERIFIED_HIGH_IMPACT_EVENT_WITHIN_WINDOW",
        "event_name": str(row.get("event_subtype") or row.get("stage")),
        "scheduled_at": row.scheduled_at_parsed.isoformat(),
        "scheduled_time_kst": row.scheduled_at_parsed.tz_convert("Asia/Seoul").isoformat(),
        "affected_assets": assets, "event_risk_action": "REDUCE_OR_DEFER_NEW_RISK", "event_blocked": True,
    }


def _incomplete() -> dict:
    return {
        "event_risk_status": "FUTURE_EVENT_COVERAGE_INCOMPLETE", "event_name": None,
        "scheduled_at": None, "scheduled_time_kst": None, "affected_assets": [],
        "event_risk_action": "DO_NOT_ASSUME_NO_EVENT", "event_blocked": False,
    }
