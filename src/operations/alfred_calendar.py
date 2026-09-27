"""Refresh ALFRED vintages and extend the operational release calendar.

The versioned baseline calendar is immutable.  On every run the official FRED
API is queried through the requested ``as_of`` date, calendars are rebuilt from
the complete returned vintage histories, and only new reference-period keys are
appended to the operational calendar.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd
import yaml


USER_AGENT = "CME-Regime-Operations/1.0"
API_LIMIT = 100_000
EARLIEST_REALTIME = "1776-07-04"

CALENDAR_COLUMNS = [
    "series_id",
    "date",
    "first_release_date",
    "first_release_value",
    "revision_1_date",
    "revision_1_value",
    "last_revision_date",
    "n_revisions",
    "latest_value",
    "revision_to_latest",
    "release_lag_days",
    "is_true_first_release",
    "release_time_note",
    "collected_at",
]


class AlfredCalendarError(RuntimeError):
    """An ALFRED request or calendar transformation failed."""


@dataclass(frozen=True)
class AlfredSeriesSpec:
    series_id: str
    frequency: str
    release_time_note: str


@dataclass(frozen=True)
class AlfredConfig:
    output_dir: Path
    baseline_calendar: Path
    api_url: str
    api_key_env: str
    request_pause_seconds: float
    series: dict[str, AlfredSeriesSpec]


def load_config(path: Path) -> AlfredConfig:
    values = yaml.safe_load(path.read_text(encoding="utf-8"))
    if values.get("schema_version") != 1:
        raise ValueError("ALFRED calendar config schema_version must be 1")
    project_root = path.resolve().parents[1]
    series: dict[str, AlfredSeriesSpec] = {}
    for series_id, item in values.get("series", {}).items():
        frequency = str(item["frequency"])
        if frequency not in {"M", "Q", "W"}:
            raise ValueError(f"unsupported frequency for {series_id}: {frequency}")
        series[str(series_id)] = AlfredSeriesSpec(
            series_id=str(series_id),
            frequency=frequency,
            release_time_note=str(item.get("release_time_note", "")),
        )
    if not series:
        raise ValueError("ALFRED calendar config has no series")
    return AlfredConfig(
        output_dir=project_root / str(values["output_dir"]),
        baseline_calendar=project_root / str(values["baseline_calendar"]),
        api_url=str(values["api_url"]),
        api_key_env=str(values["api_key_env"]),
        request_pause_seconds=float(values.get("request_pause_seconds", 0.6)),
        series=series,
    )


def _request_json(url: str, *, attempts: int = 4, timeout: int = 90) -> dict[str, Any]:
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            request = Request(url, headers={"User-Agent": USER_AGENT})
            with urlopen(request, timeout=timeout) as response:
                payload = response.read()
                declared = response.headers.get("Content-Length")
                if declared and int(declared) != len(payload):
                    raise AlfredCalendarError(
                        "response byte count does not match Content-Length"
                    )
            body = json.loads(payload.decode("utf-8"))
            if not isinstance(body, dict):
                raise AlfredCalendarError("FRED returned non-object JSON")
            return body
        except HTTPError as exc:
            last_error = exc
            if 400 <= exc.code < 500 and exc.code != 429:
                break
        except (URLError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            last_error = exc
        if attempt + 1 < attempts:
            time.sleep(min(2**attempt, 8))
    detail = type(last_error).__name__ if last_error else "unknown error"
    raise AlfredCalendarError(
        f"FRED request failed after {attempts} attempts: {detail}"
    )


def fetch_all_releases(
    spec: AlfredSeriesSpec,
    *,
    api_url: str,
    api_key: str,
    as_of: date,
) -> pd.DataFrame:
    """Fetch every vintage row known on or before ``as_of`` with pagination."""

    rows: list[dict[str, Any]] = []
    offset = 0
    while True:
        query = urlencode(
            {
                "series_id": spec.series_id,
                "api_key": api_key,
                "file_type": "json",
                "realtime_start": EARLIEST_REALTIME,
                "realtime_end": as_of.isoformat(),
                "limit": API_LIMIT,
                "offset": offset,
                "sort_order": "asc",
            }
        )
        body = _request_json(f"{api_url}?{query}")
        page = body.get("observations")
        if not isinstance(page, list):
            raise AlfredCalendarError(
                f"{spec.series_id}: observations missing from FRED response"
            )
        rows.extend(page)
        total = int(body.get("count", len(rows)))
        if len(rows) >= total or not page:
            break
        offset += len(page)
    frame = pd.DataFrame(rows)
    required = {"realtime_start", "date", "value"}
    missing = required - set(frame.columns)
    if missing:
        raise AlfredCalendarError(
            f"{spec.series_id}: response missing columns {sorted(missing)}"
        )
    realtime = pd.to_datetime(frame["realtime_start"], errors="coerce")
    if realtime.isna().any():
        raise AlfredCalendarError(f"{spec.series_id}: invalid realtime_start value")
    if (realtime.dt.date > as_of).any():
        raise AlfredCalendarError(
            f"{spec.series_id}: response contains vintages after as_of"
        )
    columns = [
        column
        for column in ("realtime_start", "realtime_end", "date", "value")
        if column in frame.columns
    ]
    return frame[columns].copy()


def period_end(reference_date: pd.Timestamp, frequency: str) -> pd.Timestamp:
    if frequency == "W":
        return reference_date.normalize()
    if frequency == "Q":
        return reference_date + pd.offsets.QuarterEnd(0)
    if frequency == "M":
        return reference_date + pd.offsets.MonthEnd(0)
    raise ValueError(f"unsupported frequency: {frequency}")


def build_calendar(
    spec: AlfredSeriesSpec,
    releases: pd.DataFrame,
    *,
    collected_at: str,
) -> pd.DataFrame:
    """Derive first release and revisions for periods that were actually released."""

    required = {"realtime_start", "date", "value"}
    missing = required - set(releases.columns)
    if missing:
        raise AlfredCalendarError(
            f"{spec.series_id}: release frame missing {sorted(missing)}"
        )
    working = releases.copy()
    working["realtime_start"] = pd.to_datetime(
        working["realtime_start"], errors="coerce"
    )
    working["date"] = pd.to_datetime(working["date"], errors="coerce")
    working["numeric_value"] = pd.to_numeric(working["value"], errors="coerce")
    record_start = working["realtime_start"].min()
    published = working.dropna(
        subset=["realtime_start", "date", "numeric_value"]
    ).sort_values(["date", "realtime_start"])
    if published.empty:
        return pd.DataFrame(columns=CALENDAR_COLUMNS)

    rows: list[dict[str, Any]] = []
    for reference_date, group in published.groupby("date", sort=True):
        changes = group.loc[
            group["numeric_value"].ne(group["numeric_value"].shift())
        ]
        first = changes.iloc[0]
        later = changes.iloc[1:]
        latest_value = float(group.iloc[-1]["numeric_value"])
        first_value = float(first["numeric_value"])
        first_date = pd.Timestamp(first["realtime_start"])
        true_first = bool(
            pd.notna(record_start)
            and first_date > record_start
            and period_end(reference_date, spec.frequency) >= record_start
        )
        rows.append(
            {
                "series_id": spec.series_id,
                "date": reference_date.date().isoformat(),
                "first_release_date": first_date.date().isoformat(),
                "first_release_value": first_value,
                "revision_1_date": (
                    pd.Timestamp(later.iloc[0]["realtime_start"]).date().isoformat()
                    if len(later)
                    else ""
                ),
                "revision_1_value": (
                    float(later.iloc[0]["numeric_value"]) if len(later) else None
                ),
                "last_revision_date": (
                    pd.Timestamp(later.iloc[-1]["realtime_start"]).date().isoformat()
                    if len(later)
                    else ""
                ),
                "n_revisions": len(later),
                "latest_value": latest_value,
                "revision_to_latest": latest_value - first_value,
                "release_lag_days": (
                    first_date - period_end(reference_date, spec.frequency)
                ).days,
                "is_true_first_release": true_first,
                "release_time_note": spec.release_time_note,
                "collected_at": collected_at,
            }
        )
    return pd.DataFrame(rows, columns=CALENDAR_COLUMNS)


def build_first_release(releases: pd.DataFrame) -> pd.DataFrame:
    working = releases.copy()
    working["numeric_value"] = pd.to_numeric(working["value"], errors="coerce")
    working["date"] = pd.to_datetime(working["date"], errors="coerce")
    working["realtime_start"] = pd.to_datetime(
        working["realtime_start"], errors="coerce"
    )
    return (
        working.dropna(subset=["date", "realtime_start", "numeric_value"])
        .sort_values(["date", "realtime_start"])
        .groupby("date", as_index=False)
        .first()[["date", "numeric_value", "realtime_start"]]
        .rename(columns={"numeric_value": "value"})
        .assign(
            date=lambda frame: frame["date"].dt.strftime("%Y-%m-%d"),
            realtime_start=lambda frame: frame["realtime_start"].dt.strftime(
                "%Y-%m-%d"
            ),
        )
    )


def stitch_calendar(
    baseline: pd.DataFrame,
    provider: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Keep baseline keys unchanged and append newly released reference periods."""

    keys = ["series_id", "date"]
    missing = set(CALENDAR_COLUMNS) - set(baseline.columns)
    if missing:
        raise AlfredCalendarError(
            f"baseline release calendar missing columns: {sorted(missing)}"
        )
    baseline = baseline.copy()
    provider = provider.copy()
    baseline["date"] = pd.to_datetime(baseline["date"]).dt.strftime("%Y-%m-%d")
    provider["date"] = pd.to_datetime(provider["date"]).dt.strftime("%Y-%m-%d")
    baseline_keys = pd.MultiIndex.from_frame(baseline[keys])
    provider_keys = pd.MultiIndex.from_frame(provider[keys])
    new_rows = provider.loc[~provider_keys.isin(baseline_keys)].copy()
    baseline["calendar_layer"] = "frozen_baseline"
    new_rows["calendar_layer"] = "operational_extension"
    stitched = (
        pd.concat([baseline, new_rows], ignore_index=True, sort=False)
        .drop_duplicates(subset=keys, keep="first")
        .sort_values(keys)
        .reset_index(drop=True)
    )
    return stitched, new_rows.sort_values(keys).reset_index(drop=True)


def overlap_differences(
    baseline: pd.DataFrame,
    provider: pd.DataFrame,
) -> pd.DataFrame:
    """Return baseline keys whose derived calendar fields changed at the source."""

    keys = ["series_id", "date"]
    compare_columns = [
        column for column in CALENDAR_COLUMNS if column not in {*keys, "collected_at"}
    ]
    left = baseline[keys + compare_columns].copy()
    right = provider[keys + compare_columns].copy()
    merged = left.merge(right, on=keys, how="inner", suffixes=("_baseline", "_provider"))
    numeric_columns = {
        "first_release_value",
        "revision_1_value",
        "n_revisions",
        "latest_value",
        "revision_to_latest",
        "release_lag_days",
    }
    date_columns = {
        "first_release_date",
        "revision_1_date",
        "last_revision_date",
    }
    different = pd.Series(False, index=merged.index)
    for column in compare_columns:
        old = merged[f"{column}_baseline"]
        new = merged[f"{column}_provider"]
        if column in numeric_columns:
            old_number = pd.to_numeric(old, errors="coerce")
            new_number = pd.to_numeric(new, errors="coerce")
            equal = np.isclose(
                old_number.to_numpy(dtype=float),
                new_number.to_numpy(dtype=float),
                rtol=0.0,
                atol=1e-12,
                equal_nan=True,
            )
        elif column in date_columns:
            old_date = pd.to_datetime(old, errors="coerce")
            new_date = pd.to_datetime(new, errors="coerce")
            equal = (old_date == new_date) | (old_date.isna() & new_date.isna())
        elif column == "is_true_first_release":
            canonical = {
                "true": "true",
                "1": "true",
                "false": "false",
                "0": "false",
                "": "<NA>",
                "nan": "<NA>",
                "none": "<NA>",
            }
            old_bool = old.astype(str).str.strip().str.lower().map(canonical)
            new_bool = new.astype(str).str.strip().str.lower().map(canonical)
            equal = old_bool.fillna("<NA>") == new_bool.fillna("<NA>")
        else:
            old_text = old.fillna("").astype(str).str.strip()
            new_text = new.fillna("").astype(str).str.strip()
            equal = old_text == new_text
        different |= ~pd.Series(equal, index=merged.index)
    return merged.loc[different].reset_index(drop=True)


def _atomic_save(frame: pd.DataFrame, stem: Path) -> None:
    stem.parent.mkdir(parents=True, exist_ok=True)
    csv_path = stem.with_suffix(".csv")
    parquet_path = stem.with_suffix(".parquet")
    csv_temp = csv_path.with_suffix(".csv.tmp")
    parquet_temp = parquet_path.with_suffix(".parquet.tmp")
    frame.to_parquet(parquet_temp, index=False)
    parquet_temp.replace(parquet_path)
    frame.to_csv(csv_temp, index=False, encoding="utf-8-sig")
    csv_temp.replace(csv_path)


def refresh_alfred_calendar(
    config: AlfredConfig,
    *,
    as_of: date,
    output_dir: Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    api_key = os.environ.get(config.api_key_env, "").strip()
    if not api_key:
        raise AlfredCalendarError(
            f"missing environment variable {config.api_key_env}"
        )
    if not config.baseline_calendar.exists():
        raise AlfredCalendarError(
            f"missing baseline calendar: {config.baseline_calendar}"
        )
    directory = output_dir or config.output_dir
    baseline = pd.read_csv(config.baseline_calendar)
    collected_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    provider_calendars: list[pd.DataFrame] = []
    status_rows: list[dict[str, Any]] = []
    for index, spec in enumerate(config.series.values()):
        try:
            releases = fetch_all_releases(
                spec,
                api_url=config.api_url,
                api_key=api_key,
                as_of=as_of,
            )
            calendar = build_calendar(spec, releases, collected_at=collected_at)
            if calendar.empty:
                raise AlfredCalendarError(
                    f"{spec.series_id}: no released observations"
                )
            provider_calendars.append(calendar)
            _atomic_save(releases, directory / "raw" / f"{spec.series_id}_all_releases")
            _atomic_save(
                build_first_release(releases),
                directory / "derived" / f"{spec.series_id}_first_release",
            )
            base_series = baseline.loc[baseline["series_id"] == spec.series_id]
            base_keys = set(base_series["date"].astype(str))
            added = calendar.loc[~calendar["date"].astype(str).isin(base_keys)]
            status_rows.append(
                {
                    "series_id": spec.series_id,
                    "frequency": spec.frequency,
                    "as_of": as_of.isoformat(),
                    "vintage_rows": len(releases),
                    "calendar_rows": len(calendar),
                    "baseline_last_reference_date": (
                        str(base_series["date"].max()) if not base_series.empty else ""
                    ),
                    "provider_last_reference_date": str(calendar["date"].max()),
                    "provider_last_release_date": str(
                        calendar["first_release_date"].max()
                    ),
                    "new_reference_periods": len(added),
                    "status": "ok",
                    "message": "",
                    "collected_at_utc": collected_at,
                }
            )
        except Exception as exc:
            message = str(exc).replace(api_key, "***")
            status_rows.append(
                {
                    "series_id": spec.series_id,
                    "frequency": spec.frequency,
                    "as_of": as_of.isoformat(),
                    "vintage_rows": 0,
                    "calendar_rows": 0,
                    "baseline_last_reference_date": "",
                    "provider_last_reference_date": "",
                    "provider_last_release_date": "",
                    "new_reference_periods": 0,
                    "status": "failed",
                    "message": message,
                    "collected_at_utc": collected_at,
                }
            )
        if index + 1 < len(config.series):
            time.sleep(config.request_pause_seconds)

    status = pd.DataFrame(status_rows)
    provider = (
        pd.concat(provider_calendars, ignore_index=True)
        if provider_calendars
        else pd.DataFrame(columns=CALENDAR_COLUMNS)
    )
    stitched, new_rows = stitch_calendar(baseline, provider)
    differences = overlap_differences(baseline, provider)
    _atomic_save(provider, directory / "provider_release_calendar")
    _atomic_save(stitched, directory / "release_calendar")
    _atomic_save(new_rows, directory / "release_calendar_new_rows")
    _atomic_save(differences, directory / "_meta" / "calendar_overlap_differences")
    _atomic_save(status, directory / "_status")
    return status, stitched, new_rows
