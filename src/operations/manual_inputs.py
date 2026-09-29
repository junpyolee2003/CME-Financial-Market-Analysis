"""Validate and stage manually maintained ISM PMI inputs.

The source workbooks are immutable.  New observations belong in the small CSV
overlay configured by ``manual_inputs_v1.yaml``.  Availability is judged from
the reference month expected as of the run date, rather than from file mtime.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar
from pandas.tseries.offsets import CustomBusinessDay
import yaml


class ManualInputError(RuntimeError):
    """A manual input file is absent, malformed, or contains invalid values."""


@dataclass(frozen=True)
class ManualSeriesSpec:
    series_id: str
    name: str
    base_file: Path
    update_file: Path
    sheet_name: str
    date_column: str
    value_column: str
    release_business_day: int
    release_time_note: str
    valid_min: float
    valid_max: float


def load_specs(path: Path) -> tuple[dict[str, ManualSeriesSpec], Mapping[str, Any]]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if config.get("schema_version") != 1:
        raise ValueError("manual-input config schema_version must be 1")
    project_root = path.resolve().parents[1]
    update_file = project_root / str(config["update_file"])
    specs: dict[str, ManualSeriesSpec] = {}
    for series_id, values in config.get("series", {}).items():
        release_day = int(values["release_business_day"])
        if release_day < 1:
            raise ValueError(f"{series_id} release_business_day must be positive")
        specs[str(series_id)] = ManualSeriesSpec(
            series_id=str(series_id),
            name=str(values["name"]),
            base_file=project_root / str(values["base_file"]),
            update_file=update_file,
            sheet_name=str(values["sheet_name"]),
            date_column=str(values["date_column"]),
            value_column=str(values["value_column"]),
            release_business_day=release_day,
            release_time_note=str(values["release_time_note"]),
            valid_min=float(values["valid_min"]),
            valid_max=float(values["valid_max"]),
        )
    if not specs:
        raise ValueError("manual-input config has no series")
    return specs, config


def nth_us_business_day(month: pd.Period, ordinal: int) -> date:
    """Return the configured US business day of a calendar month.

    This uses the US federal holiday calendar.  It is an operational convention,
    not a claim that the calendar is an official ISM release schedule.
    """

    if ordinal < 1:
        raise ValueError("ordinal must be positive")
    offset = CustomBusinessDay(calendar=USFederalHolidayCalendar())
    days = pd.date_range(
        start=month.start_time.normalize(),
        periods=ordinal,
        freq=offset,
    )
    return days[-1].date()


def expected_reference_month(as_of: date, release_business_day: int) -> pd.Period:
    """Reference month expected by end of ``as_of`` under the release rule."""

    current = pd.Period(as_of, freq="M")
    release_date = nth_us_business_day(current, release_business_day)
    return current - 1 if as_of >= release_date else current - 2


def _validate_and_shape(
    frame: pd.DataFrame,
    *,
    spec: ManualSeriesSpec,
    source: str,
) -> pd.DataFrame:
    missing = [
        column
        for column in (spec.date_column, spec.value_column)
        if column not in frame.columns
    ]
    if missing:
        raise ManualInputError(
            f"{source} missing columns for {spec.series_id}: {missing}"
        )
    dates = pd.to_datetime(frame[spec.date_column], errors="coerce")
    values = pd.to_numeric(frame[spec.value_column], errors="coerce")
    valid = dates.notna() & values.notna()
    shaped = pd.DataFrame(
        {
            "date": dates.loc[valid].dt.to_period("M").dt.to_timestamp(),
            "value": values.loc[valid].astype(float),
        }
    )
    out_of_range = ~shaped["value"].between(spec.valid_min, spec.valid_max)
    if out_of_range.any():
        bad = shaped.loc[out_of_range, ["date", "value"]].to_dict("records")
        raise ManualInputError(
            f"{spec.series_id} values outside [{spec.valid_min}, {spec.valid_max}]: {bad}"
        )
    shaped["input_source"] = source
    return shaped.drop_duplicates(subset=["date"], keep="last")


def merge_manual_series(
    base: pd.DataFrame,
    updates: pd.DataFrame,
    spec: ManualSeriesSpec,
) -> pd.DataFrame:
    """Overlay valid CSV updates on the immutable workbook history."""

    base_rows = _validate_and_shape(base, spec=spec, source="base_workbook")
    if spec.date_column not in updates.columns:
        if updates.empty:
            update_rows = pd.DataFrame(columns=base_rows.columns)
        else:
            raise ManualInputError(
                f"manual update file missing date column {spec.date_column}"
            )
    elif spec.value_column not in updates.columns:
        raise ManualInputError(
            f"manual update file missing value column {spec.value_column}"
        )
    else:
        update_rows = _validate_and_shape(
            updates,
            spec=spec,
            source="manual_update",
        )
    merged = (
        pd.concat([base_rows, update_rows], ignore_index=True)
        .drop_duplicates(subset=["date"], keep="last")
        .sort_values("date")
        .reset_index(drop=True)
    )
    merged["date"] = merged["date"].dt.strftime("%Y-%m-%d")
    merged["series_id"] = spec.series_id
    merged["name"] = spec.name
    return merged[
        ["date", "series_id", "name", "value", "input_source"]
    ]


def build_manual_status(
    frame: pd.DataFrame,
    spec: ManualSeriesSpec,
    *,
    as_of: date,
    collected_at: str,
    error: str = "",
) -> dict[str, Any]:
    expected = expected_reference_month(as_of, spec.release_business_day)
    release_date = nth_us_business_day(
        pd.Period(as_of, freq="M"), spec.release_business_day
    )
    if error:
        status = "failed"
        action = "manual_update_required"
        latest_period = ""
        latest_value: float | str = ""
        latest_source = ""
        months_behind: int | str = ""
        eligible = False
        message = error
    else:
        dates = pd.to_datetime(frame["date"], errors="coerce")
        allowed = frame.loc[dates.dt.to_period("M") <= expected].copy()
        if allowed.empty:
            status = "failed"
            action = "manual_update_required"
            latest_period = ""
            latest_value = ""
            latest_source = ""
            months_behind = ""
            eligible = False
            message = "no observations available by the expected reference month"
        else:
            latest = allowed.sort_values("date").iloc[-1]
            latest_month = pd.Period(latest["date"], freq="M")
            months_behind = expected.ordinal - latest_month.ordinal
            latest_period = str(latest_month)
            latest_value = float(latest["value"])
            latest_source = str(latest["input_source"])
            eligible = months_behind <= 0
            status = "ok" if eligible else "stale"
            action = "none" if eligible else "manual_update_required"
            message = (
                ""
                if eligible
                else f"expected {expected}; latest available is {latest_month}"
            )
    return {
        "series_id": spec.series_id,
        "name": spec.name,
        "as_of": as_of.isoformat(),
        "expected_reference_month": str(expected),
        "expected_release_date": release_date.isoformat(),
        "latest_reference_month": latest_period,
        "latest_value": latest_value,
        "latest_input_source": latest_source,
        "months_behind": months_behind,
        "status": status,
        "action": action,
        "eligible_for_regime": eligible,
        "message": message,
        "release_time_note": spec.release_time_note,
        "base_file": str(spec.base_file),
        "update_file": str(spec.update_file),
        "collected_at_utc": collected_at,
    }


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


def refresh_manual_inputs(
    specs: Mapping[str, ManualSeriesSpec],
    *,
    output_dir: Path,
    as_of: date,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    collected_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    status_rows: list[dict[str, Any]] = []
    available_frames: list[pd.DataFrame] = []
    update_cache: dict[Path, pd.DataFrame] = {}

    for spec in specs.values():
        try:
            if not spec.base_file.exists():
                raise ManualInputError(f"missing base workbook: {spec.base_file}")
            base = pd.read_excel(spec.base_file, sheet_name=spec.sheet_name)
            if spec.update_file not in update_cache:
                if spec.update_file.exists():
                    update_cache[spec.update_file] = pd.read_csv(spec.update_file)
                else:
                    update_cache[spec.update_file] = pd.DataFrame()
            merged = merge_manual_series(base, update_cache[spec.update_file], spec)
            expected = expected_reference_month(as_of, spec.release_business_day)
            eligible_history = merged.loc[
                pd.to_datetime(merged["date"]).dt.to_period("M") <= expected
            ].copy()
            available_frames.append(eligible_history)
            status_rows.append(
                build_manual_status(
                    merged,
                    spec,
                    as_of=as_of,
                    collected_at=collected_at,
                )
            )
        except Exception as exc:
            status_rows.append(
                build_manual_status(
                    pd.DataFrame(),
                    spec,
                    as_of=as_of,
                    collected_at=collected_at,
                    error=str(exc),
                )
            )

    history = (
        pd.concat(available_frames, ignore_index=True)
        if available_frames
        else pd.DataFrame(
            columns=["date", "series_id", "name", "value", "input_source"]
        )
    )
    status = pd.DataFrame(status_rows)
    _atomic_save(history, output_dir / "manual_inputs_long")
    _atomic_save(status, output_dir / "_status")

    healthy_ids = set(
        status.loc[status["eligible_for_regime"] == True, "series_id"]  # noqa: E712
    )
    eligible = (
        history.loc[history["series_id"].isin(healthy_ids)]
        .sort_values("date")
        .groupby("series_id", as_index=False)
        .tail(1)
        .sort_values("series_id")
        .reset_index(drop=True)
    )
    _atomic_save(eligible, output_dir / "regime_eligible_latest")
    return status, eligible
