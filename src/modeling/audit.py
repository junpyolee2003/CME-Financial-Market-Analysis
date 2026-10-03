from __future__ import annotations

import pandas as pd


def quality_audit(frame: pd.DataFrame,date_column: str) -> dict:
    dates=pd.to_datetime(frame[date_column],errors="coerce",utc=True)
    return {"rows":len(frame),"invalid_timestamps":int(dates.isna().sum()),"duplicate_timestamps":int(dates.duplicated().sum()),"unsorted_records":int(not dates.dropna().is_monotonic_increasing),"classification":"FLAGGED" if dates.isna().any() or dates.duplicated().any() else "INCLUDED","reason":"No rows silently deleted"}


def quality_audit_rows(frame: pd.DataFrame, date_column: str, *, asset: str) -> list[dict]:
    """Return explicit flags; this audit never mutates or silently drops input rows."""
    dates = pd.to_datetime(frame[date_column], errors="coerce", utc=True)
    close = pd.to_numeric(frame.get("Close", pd.Series(index=frame.index, dtype=float)), errors="coerce")
    returns = close.pct_change(fill_method=None)
    ohlc = [column for column in ["Open", "High", "Low", "Close"] if column in frame]
    invalid_ohlc = 0
    if len(ohlc) == 4:
        values = frame[ohlc].apply(pd.to_numeric, errors="coerce")
        invalid_ohlc = int(((values.High < values.Low) | (values.High < values[["Open", "Close"]].max(axis=1)) | (values.Low > values[["Open", "Close"]].min(axis=1)) | values.le(0).any(axis=1)).sum())
    gap_days = dates.sort_values().diff().dt.total_seconds().div(86400)
    stale_run = close.eq(close.shift()).rolling(6).sum().ge(5)
    checks = {
        "duplicate_timestamps": int(dates.duplicated().sum()),
        "unsorted_records": int(not dates.dropna().is_monotonic_increasing),
        "invalid_ohlc": invalid_ohlc,
        "stale_spans": int(stale_run.sum()),
        "abnormal_gaps": int(gap_days.gt(10).sum()),
        "extreme_observations": int(returns.abs().gt(0.50).sum()),
        "unit_changes": int((close.div(close.shift()).abs().gt(10) | close.div(close.shift()).abs().lt(0.1)).sum()),
        "provider_definition_changes": None,
        "calendar_mismatch": int(dates.dt.dayofweek.ge(5).sum()),
        "release_date_mismatch": None,
        "roll_artifacts": int(returns.abs().gt(0.25).sum()),
        "missingness_clusters": int(close.isna().rolling(5).sum().ge(3).sum()),
        "timezone_inconsistencies": int(dates.isna().sum()),
        "ambiguous_event_timestamps": None,
        "ambiguous_legislative_stages": None,
    }
    rows = []
    for check, count in checks.items():
        manual = count is None
        rows.append({
            "asset": asset,
            "check": check,
            "classification": "FLAGGED" if manual or count else "INCLUDED",
            "count": "" if manual else count,
            "reason": "MANUAL_SOURCE_METADATA_REVIEW_REQUIRED" if manual else ("OBSERVATIONS_RETAINED_FOR_REVIEW" if count else "NO_STRUCTURAL_VIOLATION_DETECTED"),
            "rows_silently_deleted": 0,
        })
    return rows
