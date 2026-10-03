"""Versioned source-specific availability policies for date-level EOD research."""
from __future__ import annotations

import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar
from pandas.tseries.offsets import CustomBusinessDay

from .registry import load_source_availability_registry


NEXT_SESSION_POLICIES = {
    "H15_NEXT_RELEASE_SESSION",
    "NEXT_OFFICIAL_SESSION_CONSERVATIVE",
    "FRED_SPREAD_POST_CLOSE_NEXT_SESSION",
    "ICE_CLOSE_NEXT_SESSION_CONSERVATIVE",
    "FROZEN_REGIME_GOVERNED",
}
SAME_SESSION_POLICIES = {
    "CBOE_SAME_SESSION_CLOSE",
    "MARKET_CLOSE_SAME_SESSION",
    "KNOWN_CALENDAR_SAME_SESSION",
}
EXPLICIT_RELEASE_POLICIES = {"ALFRED_FIRST_RELEASE", "CFTC_OFFICIAL_RELEASE"}
EIA_POLICY = "EIA_CONSERVATIVE_RELEASE"
US_FEDERAL_SESSION = CustomBusinessDay(calendar=USFederalHolidayCalendar())


def policy_for_series(series_id: str) -> str:
    registry = load_source_availability_registry()
    try:
        return registry["series"][series_id]
    except KeyError as exc:
        raise KeyError(f"no source availability policy registered for {series_id}") from exc


def apply_availability_policy(
    reference_dates: pd.Series,
    policy_id: str,
    *,
    explicit_available_at: pd.Series | None = None,
) -> pd.Series:
    """Map reference dates to first usable session labels without fake times."""
    registry = load_source_availability_registry()
    if policy_id not in registry["policies"]:
        raise KeyError(f"unknown availability policy: {policy_id}")
    reference = pd.to_datetime(reference_dates, errors="coerce", utc=True)
    if policy_id in NEXT_SESSION_POLICIES:
        # Map elementwise to avoid non-vectorized offset ambiguity and preserve UTC.
        return reference.map(lambda value: value + US_FEDERAL_SESSION if pd.notna(value) else pd.NaT)
    if policy_id in SAME_SESSION_POLICIES:
        return reference
    if policy_id in EXPLICIT_RELEASE_POLICIES:
        if explicit_available_at is None:
            raise ValueError(f"{policy_id} requires explicit_available_at")
        return pd.to_datetime(explicit_available_at, errors="coerce", utc=True)
    if policy_id == EIA_POLICY:
        return reference + pd.offsets.Day(7)
    raise ValueError(f"policy implementation missing: {policy_id}")


def validate_policy_assignment(reference_dates: pd.Series, available_dates: pd.Series, policy_id: str) -> None:
    """Fail if assigned dates disagree with the registered policy."""
    if policy_id in EXPLICIT_RELEASE_POLICIES:
        reference = pd.to_datetime(reference_dates, errors="coerce", utc=True)
        available = pd.to_datetime(available_dates, errors="coerce", utc=True)
        if (available < reference).fillna(False).any():
            raise AssertionError(f"{policy_id} availability precedes reference date")
        return
    expected = apply_availability_policy(reference_dates, policy_id)
    actual = pd.to_datetime(available_dates, errors="coerce", utc=True)
    if not expected.equals(actual):
        raise AssertionError(f"assigned availability violates {policy_id}")
