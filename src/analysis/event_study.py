"""Validation and surprise construction for macro event inputs."""

from __future__ import annotations

import pandas as pd


REQUIRED_CONSENSUS_COLUMNS = (
    "event_id",
    "reference_period",
    "release_date",
    "release_time_et",
    "measure",
    "actual",
    "consensus",
    "unit",
    "source_url",
    "collected_at",
)

ALLOWED_CPI_MEASURES = {
    "headline_mom",
    "headline_yoy",
    "core_mom",
    "core_yoy",
}


def validate_consensus(frame: pd.DataFrame) -> pd.DataFrame:
    """Validate event-level consensus observations without filling gaps."""

    missing = [column for column in REQUIRED_CONSENSUS_COLUMNS if column not in frame]
    if missing:
        raise KeyError(f"Missing CPI consensus columns: {missing}")
    if frame.empty:
        raise ValueError("No CPI consensus observations are available.")

    result = frame.copy()
    result["reference_period"] = pd.to_datetime(
        result["reference_period"], errors="coerce"
    )
    result["release_date"] = pd.to_datetime(result["release_date"], errors="coerce")
    result["actual"] = pd.to_numeric(result["actual"], errors="coerce")
    result["consensus"] = pd.to_numeric(result["consensus"], errors="coerce")

    required_values = [
        "event_id",
        "reference_period",
        "release_date",
        "measure",
        "actual",
        "consensus",
        "unit",
        "source_url",
    ]
    if result[required_values].isna().any().any():
        raise ValueError("CPI consensus input contains missing required values.")
    unknown = sorted(set(result["measure"]) - ALLOWED_CPI_MEASURES)
    if unknown:
        raise ValueError(f"Unknown CPI measures: {unknown}")
    if result.duplicated(["event_id", "measure"]).any():
        raise ValueError("CPI consensus input has duplicate event_id/measure rows.")
    if result["source_url"].astype(str).str.strip().eq("").any():
        raise ValueError("Every CPI consensus row requires a source URL.")
    return result.sort_values(["release_date", "measure"]).reset_index(drop=True)


def build_surprise_table(frame: pd.DataFrame) -> pd.DataFrame:
    """Calculate raw same-unit surprises after strict validation."""

    result = validate_consensus(frame)
    result["surprise"] = result["actual"] - result["consensus"]
    result["surprise_sign"] = "zero"
    result.loc[result["surprise"] > 0, "surprise_sign"] = "positive"
    result.loc[result["surprise"] < 0, "surprise_sign"] = "negative"
    return result


def assign_prior_regime(events: pd.DataFrame, regimes: pd.DataFrame) -> pd.DataFrame:
    """Attach the latest regime strictly before each release date."""

    if "release_date" not in events or "date" not in regimes or "regime" not in regimes:
        raise KeyError("Events need release_date; regimes need date and regime.")
    left = events.copy()
    right = regimes[["date", "regime"]].copy()
    left["release_date"] = pd.to_datetime(left["release_date"])
    right["date"] = pd.to_datetime(right["date"])
    left = left.sort_values("release_date")
    right = right.sort_values("date")
    return pd.merge_asof(
        left,
        right,
        left_on="release_date",
        right_on="date",
        direction="backward",
        allow_exact_matches=False,
    ).rename(columns={"date": "regime_asof_date", "regime": "prior_regime"})
