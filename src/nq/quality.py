"""Frequency-aware freshness and non-destructive NQ data-quality checks."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Iterable

import numpy as np
import pandas as pd


QUALITY_COLUMNS = [
    "series_id",
    "row_number",
    "date",
    "contract",
    "severity",
    "flag",
    "message",
]


def business_day_age(latest: date, as_of: date) -> int:
    """Return weekdays after ``latest`` through ``as_of`` (holiday-neutral)."""

    if latest >= as_of:
        return 0
    return int(
        np.busday_count(
            np.datetime64(latest + timedelta(days=1), "D"),
            np.datetime64(as_of + timedelta(days=1), "D"),
        )
    )


def freshness_status(
    latest: date | None,
    as_of: date,
    max_age_business_days: int,
    *,
    critical: bool,
    available: bool = True,
    valid: bool = True,
) -> tuple[str, int | None, str]:
    """Classify a source without treating weekly/monthly data as daily."""

    if not available:
        return "MISSING", None, "source file is unavailable"
    if not valid:
        return "INVALID", None, "source failed structural validation"
    if latest is None:
        return "MISSING", None, "no valid observation date"
    if latest > as_of:
        return "INVALID", None, "latest observation is after requested as-of"
    age = business_day_age(latest, as_of)
    if age > int(max_age_business_days):
        role = "critical" if critical else "noncritical"
        return "STALE", age, f"{role} source is {age} business days old"
    return "OK", age, f"latest observation is {age} business days old"


def _flag(
    series_id: str,
    row_number: int | None,
    row_date: object,
    contract: object,
    severity: str,
    code: str,
    message: str,
) -> dict[str, object]:
    return {
        "series_id": series_id,
        "row_number": row_number,
        "date": row_date,
        "contract": contract,
        "severity": severity,
        "flag": code,
        "message": message,
    }


def validate_ohlc(frame: pd.DataFrame, *, series_id: str = "NQ") -> pd.DataFrame:
    """Flag invalid futures rows; never delete or repair source observations."""

    required = {
        "date",
        "contract",
        "open",
        "high",
        "low",
        "close",
        "settlement",
        "volume",
        "open_interest",
        "expiration_date",
    }
    missing = sorted(required.difference(frame.columns))
    if missing:
        return pd.DataFrame(
            [
                _flag(
                    series_id,
                    None,
                    None,
                    None,
                    "ERROR",
                    "MISSING_COLUMNS",
                    ",".join(missing),
                )
            ],
            columns=QUALITY_COLUMNS,
        )
    work = frame.copy()
    parsed_date = pd.to_datetime(work["date"], errors="coerce")
    parsed_expiry = pd.to_datetime(work["expiration_date"], errors="coerce")
    numeric_columns = ["open", "high", "low", "close", "settlement", "volume", "open_interest"]
    numeric = {column: pd.to_numeric(work[column], errors="coerce") for column in numeric_columns}
    flags: list[dict[str, object]] = []
    for index in work.index:
        row_date = work.at[index, "date"]
        contract = work.at[index, "contract"]
        if pd.isna(parsed_date.loc[index]):
            flags.append(_flag(series_id, int(index), row_date, contract, "ERROR", "INVALID_DATE", "date is not parseable"))
        if pd.isna(parsed_expiry.loc[index]):
            flags.append(_flag(series_id, int(index), row_date, contract, "ERROR", "INVALID_EXPIRY", "expiration_date is missing or invalid; it is not inferred"))
        values = {column: numeric[column].loc[index] for column in numeric_columns}
        if any(pd.isna(values[column]) for column in ("open", "high", "low", "close")):
            flags.append(_flag(series_id, int(index), row_date, contract, "ERROR", "INVALID_OHLC", "one or more OHLC values are nonnumeric"))
            continue
        if pd.isna(values["settlement"]):
            flags.append(_flag(series_id, int(index), row_date, contract, "ERROR", "INVALID_SETTLEMENT", "settlement is nonnumeric or missing; close is not substituted"))
        if values["high"] < max(values["open"], values["close"], values["low"]):
            flags.append(_flag(series_id, int(index), row_date, contract, "ERROR", "HIGH_CONSTRAINT", "high is below open, close, or low"))
        if values["low"] > min(values["open"], values["close"], values["high"]):
            flags.append(_flag(series_id, int(index), row_date, contract, "ERROR", "LOW_CONSTRAINT", "low is above open, close, or high"))
        if pd.notna(values["volume"]) and values["volume"] < 0:
            flags.append(_flag(series_id, int(index), row_date, contract, "ERROR", "NEGATIVE_VOLUME", "volume is negative"))
        if pd.notna(values["open_interest"]) and values["open_interest"] < 0:
            flags.append(_flag(series_id, int(index), row_date, contract, "ERROR", "NEGATIVE_OPEN_INTEREST", "open interest is negative"))
    duplicate = work.duplicated(["date", "contract"], keep=False)
    for index in work.index[duplicate]:
        flags.append(_flag(series_id, int(index), work.at[index, "date"], work.at[index, "contract"], "ERROR", "DUPLICATE_DATE_CONTRACT", "duplicate date/contract pair"))
    ordered = work.assign(_date=parsed_date).dropna(subset=["_date"])
    for contract, group in ordered.groupby("contract", sort=False):
        if not group["_date"].is_monotonic_increasing:
            flags.append(_flag(series_id, None, None, contract, "ERROR", "NON_MONOTONIC_DATES", "contract observations are not date-monotonic"))
        gaps = group.sort_values("_date")["_date"].diff().dt.days
        for index in gaps.index[gaps.gt(10)]:
            flags.append(_flag(series_id, int(index), work.at[index, "date"], contract, "WARNING", "UNEXPLAINED_GAP", f"calendar gap is {int(gaps.loc[index])} days"))
    return pd.DataFrame(flags, columns=QUALITY_COLUMNS)


def validate_generic(
    frame: pd.DataFrame,
    *,
    series_id: str,
    date_column: str,
    value_column: str,
    available_at_column: str | None = None,
    as_of: date | None = None,
) -> pd.DataFrame:
    """Validate a generic source while preserving every original row."""

    required = {date_column, value_column}
    if available_at_column:
        required.add(available_at_column)
    missing = sorted(required.difference(frame.columns))
    if missing:
        return pd.DataFrame([_flag(series_id, None, None, None, "ERROR", "MISSING_COLUMNS", ",".join(missing))], columns=QUALITY_COLUMNS)
    dates = pd.to_datetime(frame[date_column], errors="coerce")
    values = pd.to_numeric(frame[value_column], errors="coerce")
    flags: list[dict[str, object]] = []
    for index in frame.index[dates.isna()]:
        flags.append(_flag(series_id, int(index), frame.at[index, date_column], None, "ERROR", "INVALID_DATE", "date is not parseable"))
    missing_tokens = frame[value_column].astype(str).str.strip().isin({"", ".", "nan", "NaN", "None"})
    for index in frame.index[values.isna() & frame[value_column].notna() & ~missing_tokens]:
        flags.append(_flag(series_id, int(index), frame.at[index, date_column], None, "ERROR", "INVALID_VALUE", "value is not numeric"))
    duplicate = dates.notna() & dates.duplicated(keep=False)
    for index in frame.index[duplicate]:
        flags.append(_flag(series_id, int(index), frame.at[index, date_column], None, "WARNING", "DUPLICATE_DATE", "duplicate observation date"))
    valid_dates = dates.dropna()
    if not valid_dates.is_monotonic_increasing:
        flags.append(_flag(series_id, None, None, None, "WARNING", "NON_MONOTONIC_DATES", "source dates are not monotonic"))
    if available_at_column and as_of is not None:
        available = pd.to_datetime(frame[available_at_column], errors="coerce")
        future = available.dt.date.gt(as_of)
        for index in frame.index[future.fillna(False)]:
            flags.append(_flag(series_id, int(index), frame.at[index, date_column], None, "ERROR", "ASOF_LEAKAGE", "available_at is after requested as-of"))
    return pd.DataFrame(flags, columns=QUALITY_COLUMNS)


def has_errors(flags: pd.DataFrame, allowed: Iterable[str] = ()) -> bool:
    if flags.empty:
        return False
    selected = flags.loc[~flags["flag"].isin(set(allowed))]
    return selected["severity"].eq("ERROR").any()
