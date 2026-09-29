"""Refresh the four daily market-confirmation inputs used by the regime model.

The frozen 2026-09-23 baseline remains immutable.  This module writes a separate
operational cache and records freshness explicitly so an old value cannot be
silently presented as current.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import time
from typing import Any, Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd
import yaml


USER_AGENT = "CME-Regime-Operations/1.0"
RAW_COLUMNS = {
    "fred": ("date", "value", "realtime_start", "realtime_end"),
    "yfinance": (
        "date",
        "open",
        "high",
        "low",
        "close",
        "adjusted_close",
        "volume",
    ),
    "cboe_csv": ("DATE", "SKEW"),
    "eodhd": (
        "date",
        "open",
        "high",
        "low",
        "close",
        "adjusted_close",
        "volume",
    ),
}


class MarketInputError(RuntimeError):
    """One source could not produce a valid market-input series."""


@dataclass(frozen=True)
class SeriesSpec:
    series_id: str
    name: str
    provider: str
    symbol: str
    source_tier: str
    source_url: str
    start_date: date
    date_column: str
    value_column: str
    baseline_path: Path
    max_age_business_days: int
    notes: str
    api_key_env: str | None = None


def load_specs(path: Path) -> tuple[dict[str, SeriesSpec], Mapping[str, Any]]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if config.get("schema_version") != 1:
        raise ValueError("market-input config schema_version must be 1")

    specs: dict[str, SeriesSpec] = {}
    for series_id, values in config.get("series", {}).items():
        spec = SeriesSpec(
            series_id=str(series_id),
            name=str(values["name"]),
            provider=str(values["provider"]),
            symbol=str(values["symbol"]),
            source_tier=str(values["source_tier"]),
            source_url=str(values["source_url"]),
            api_key_env=values.get("api_key_env"),
            start_date=date.fromisoformat(str(values["start_date"])),
            date_column=str(values["date_column"]),
            value_column=str(values["value_column"]),
            baseline_path=(
                path.resolve().parents[1] / str(values["baseline_path"])
            ),
            max_age_business_days=int(values["max_age_business_days"]),
            notes=str(values.get("notes", "")),
        )
        if spec.provider not in RAW_COLUMNS:
            raise ValueError(
                f"Unsupported provider for {series_id}: {spec.provider}"
            )
        specs[spec.series_id] = spec
    if not specs:
        raise ValueError("market-input config has no series")
    return specs, config


def load_env_file(path: Path | None) -> None:
    """Load simple KEY=VALUE entries without overriding process variables."""

    if path is None or not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value:
            os.environ.setdefault(key, value)


def _request_bytes(url: str, *, attempts: int = 4, timeout: int = 60) -> bytes:
    """GET bytes with bounded exponential backoff and no URL in errors.

    URLs may contain API tokens, so exceptions deliberately omit the URL.
    """

    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            request = Request(url, headers={"User-Agent": USER_AGENT})
            with urlopen(request, timeout=timeout) as response:
                payload = response.read()
                declared = response.headers.get("Content-Length")
                if declared and int(declared) != len(payload):
                    raise MarketInputError(
                        "response byte count does not match Content-Length"
                    )
                return payload
        except HTTPError as exc:
            last_error = exc
            if 400 <= exc.code < 500 and exc.code != 429:
                break
        except (URLError, OSError, MarketInputError) as exc:
            last_error = exc
        if attempt + 1 < attempts:
            time.sleep(min(2**attempt, 8))
    detail = type(last_error).__name__ if last_error else "unknown error"
    raise MarketInputError(f"HTTP request failed after {attempts} attempts: {detail}")


def _json_rows(payload: bytes, source: str) -> list[dict[str, Any]]:
    try:
        rows = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MarketInputError(f"{source} returned invalid JSON") from exc
    if not isinstance(rows, list):
        raise MarketInputError(f"{source} returned a non-list JSON payload")
    return rows


def fetch_fred(spec: SeriesSpec, start: date, end: date) -> pd.DataFrame:
    if not spec.api_key_env:
        raise MarketInputError(f"{spec.series_id} has no api_key_env")
    api_key = os.environ.get(spec.api_key_env, "").strip()
    if not api_key:
        raise MarketInputError(f"missing environment variable {spec.api_key_env}")
    query = urlencode(
        {
            "series_id": spec.symbol,
            "api_key": api_key,
            "file_type": "json",
            "observation_start": start.isoformat(),
            "observation_end": end.isoformat(),
        }
    )
    payload = _request_bytes(f"{spec.source_url}?{query}")
    try:
        body = json.loads(payload.decode("utf-8"))
        rows = body["observations"]
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise MarketInputError("FRED returned an invalid observations payload") from exc
    return pd.DataFrame(rows)


def fetch_eodhd(spec: SeriesSpec, start: date, end: date) -> pd.DataFrame:
    if not spec.api_key_env:
        raise MarketInputError(f"{spec.series_id} has no api_key_env")
    api_key = os.environ.get(spec.api_key_env, "").strip()
    if not api_key:
        raise MarketInputError(f"missing environment variable {spec.api_key_env}")
    query = urlencode(
        {
            "api_token": api_key,
            "fmt": "json",
            "from": start.isoformat(),
            "to": end.isoformat(),
            "period": "d",
            "order": "a",
        }
    )
    rows = _json_rows(_request_bytes(f"{spec.source_url}?{query}"), "EODHD")
    return pd.DataFrame(rows)


def fetch_cboe_csv(spec: SeriesSpec, start: date, end: date) -> pd.DataFrame:
    del start, end
    payload = _request_bytes(spec.source_url)
    try:
        return pd.read_csv(BytesIO(payload))
    except Exception as exc:
        raise MarketInputError("Cboe returned an unreadable CSV") from exc


def fetch_yfinance(spec: SeriesSpec, start: date, end: date) -> pd.DataFrame:
    try:
        import yfinance as yf
    except ImportError as exc:
        raise MarketInputError(
            "yfinance is required; install requirements-analysis.txt"
        ) from exc

    last_error: Exception | None = None
    frame = pd.DataFrame()
    for attempt in range(3):
        try:
            frame = yf.download(
                spec.symbol,
                start=start.isoformat(),
                end=(end + timedelta(days=1)).isoformat(),
                interval="1d",
                auto_adjust=False,
                progress=False,
                threads=False,
            )
            if not frame.empty:
                break
            last_error = MarketInputError("Yahoo Finance returned no rows")
        except Exception as exc:  # yfinance exposes several transport errors
            last_error = exc
        if attempt < 2:
            time.sleep(2**attempt)
    if frame.empty:
        detail = type(last_error).__name__ if last_error else "empty response"
        raise MarketInputError(f"Yahoo Finance failed after 3 attempts: {detail}")

    if isinstance(frame.columns, pd.MultiIndex):
        frame.columns = [str(column[0]) for column in frame.columns]
    frame = frame.reset_index()
    frame.columns = [
        str(column).strip().lower().replace(" ", "_")
        for column in frame.columns
    ]
    return frame


FETCHERS: dict[str, Callable[[SeriesSpec, date, date], pd.DataFrame]] = {
    "fred": fetch_fred,
    "yfinance": fetch_yfinance,
    "cboe_csv": fetch_cboe_csv,
    "eodhd": fetch_eodhd,
}


def merge_frames(
    existing: pd.DataFrame,
    fresh: pd.DataFrame,
    *,
    date_column: str,
    as_of: date,
) -> pd.DataFrame:
    frames = [frame for frame in (existing, fresh) if not frame.empty]
    if not frames:
        return pd.DataFrame()
    merged = pd.concat(frames, ignore_index=True, sort=False)
    if date_column not in merged.columns:
        raise MarketInputError(f"source is missing date column {date_column}")
    parsed = pd.to_datetime(merged[date_column], errors="coerce")
    merged = merged.loc[parsed.notna()].copy()
    parsed = parsed.loc[parsed.notna()]
    merged[date_column] = parsed.dt.strftime("%Y-%m-%d")
    merged = merged.loc[parsed.dt.date <= as_of].copy()
    return (
        merged.drop_duplicates(subset=[date_column], keep="last")
        .sort_values(date_column)
        .reset_index(drop=True)
    )


def normalize_frame(frame: pd.DataFrame, spec: SeriesSpec) -> pd.DataFrame:
    missing = [
        column
        for column in (spec.date_column, spec.value_column)
        if column not in frame.columns
    ]
    if missing:
        raise MarketInputError(
            f"{spec.series_id} is missing required columns: {missing}"
        )
    dates = pd.to_datetime(frame[spec.date_column], errors="coerce")
    values = pd.to_numeric(frame[spec.value_column], errors="coerce")
    valid = dates.notna() & values.notna()
    normalized = pd.DataFrame(
        {
            "date": dates.loc[valid].dt.strftime("%Y-%m-%d"),
            "value": values.loc[valid].astype(float),
        }
    )
    normalized["series_id"] = spec.series_id
    normalized["name"] = spec.name
    normalized["provider"] = spec.provider
    normalized["source_tier"] = spec.source_tier
    normalized["symbol"] = spec.symbol
    normalized["data_layer"] = "operational_provider"
    return normalized[
        [
            "date",
            "series_id",
            "name",
            "value",
            "provider",
            "source_tier",
            "symbol",
            "data_layer",
        ]
    ].reset_index(drop=True)


def stitch_frozen_baseline(
    provider_frame: pd.DataFrame,
    spec: SeriesSpec,
) -> tuple[pd.DataFrame, str]:
    """Preserve the frozen history and append provider rows after its last date.

    Vendors can revise continuous futures or carry a different historical MOVE
    construction.  Replacing the calibration history would invalidate the
    frozen model, so the cutover is explicit and the two layers are labelled.
    """

    if not spec.baseline_path.exists():
        raise MarketInputError(
            f"missing frozen baseline for {spec.series_id}: {spec.baseline_path}"
        )
    baseline = pd.read_csv(spec.baseline_path)
    if not {"date", "value"}.issubset(baseline.columns):
        raise MarketInputError(
            f"frozen baseline for {spec.series_id} must contain date,value"
        )
    dates = pd.to_datetime(baseline["date"], errors="coerce")
    values = pd.to_numeric(baseline["value"], errors="coerce")
    valid = dates.notna() & values.notna()
    baseline = pd.DataFrame(
        {
            "date": dates.loc[valid].dt.strftime("%Y-%m-%d"),
            "series_id": spec.series_id,
            "name": spec.name,
            "value": values.loc[valid].astype(float),
            "provider": "frozen_baseline",
            "source_tier": "frozen_reproducible",
            "symbol": spec.symbol,
            "data_layer": "frozen_baseline",
        }
    ).drop_duplicates(subset=["date"], keep="last")
    if baseline.empty:
        raise MarketInputError(f"frozen baseline for {spec.series_id} is empty")

    baseline_end = str(baseline["date"].max())
    extension = provider_frame.loc[provider_frame["date"] > baseline_end].copy()
    combined = (
        pd.concat([baseline, extension], ignore_index=True)
        .drop_duplicates(subset=["date"], keep="first")
        .sort_values("date")
        .reset_index(drop=True)
    )
    return combined, baseline_end


def business_day_age(last_observation: date, as_of: date) -> int:
    if last_observation >= as_of:
        return 0
    start = np.datetime64(last_observation + timedelta(days=1), "D")
    end = np.datetime64(as_of + timedelta(days=1), "D")
    return int(np.busday_count(start, end))


def build_status(
    normalized: pd.DataFrame,
    spec: SeriesSpec,
    *,
    as_of: date,
    collected_at: str,
    error: str = "",
) -> dict[str, Any]:
    if error:
        status = "failed"
        start_date = end_date = ""
        n_obs = 0
        age: int | None = None
        message = error
    elif normalized.empty:
        status = "failed"
        start_date = end_date = ""
        n_obs = 0
        age = None
        message = "no numeric observations"
    else:
        start_date = str(normalized["date"].iloc[0])
        end_date = str(normalized["date"].iloc[-1])
        n_obs = len(normalized)
        age = business_day_age(date.fromisoformat(end_date), as_of)
        status = "ok" if age <= spec.max_age_business_days else "stale"
        message = (
            ""
            if status == "ok"
            else f"latest observation is {age} weekdays behind as_of"
        )
    return {
        "series_id": spec.series_id,
        "name": spec.name,
        "provider": spec.provider,
        "symbol": spec.symbol,
        "source_tier": spec.source_tier,
        "source_url": spec.source_url,
        "as_of": as_of.isoformat(),
        "start_date": start_date,
        "end_date": end_date,
        "n_obs": n_obs,
        "age_business_days": age,
        "max_age_business_days": spec.max_age_business_days,
        "status": status,
        "message": message,
        "collected_at_utc": collected_at,
        "notes": spec.notes,
    }


def _read_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path, dtype_backend="numpy_nullable")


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


def _incremental_start(
    existing: pd.DataFrame,
    spec: SeriesSpec,
    overlap_days: int,
    full: bool,
) -> date:
    if full or existing.empty or spec.date_column not in existing.columns:
        return spec.start_date
    dates = pd.to_datetime(existing[spec.date_column], errors="coerce").dropna()
    if dates.empty:
        return spec.start_date
    return max(spec.start_date, dates.max().date() - timedelta(days=overlap_days))


def refresh_market_inputs(
    specs: Mapping[str, SeriesSpec],
    *,
    output_dir: Path,
    as_of: date,
    overlap_days: int = 10,
    full: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    collected_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    raw_dir = output_dir / "raw"
    normalized_frames: list[pd.DataFrame] = []
    status_rows: list[dict[str, Any]] = []

    for spec in specs.values():
        raw_stem = raw_dir / spec.series_id
        existing = _read_csv(raw_stem.with_suffix(".csv"))
        try:
            start = _incremental_start(existing, spec, overlap_days, full)
            fresh = FETCHERS[spec.provider](spec, start, as_of)
            merged = merge_frames(
                existing,
                fresh,
                date_column=spec.date_column,
                as_of=as_of,
            )
            provider_normalized = normalize_frame(merged, spec)
            if provider_normalized.empty:
                raise MarketInputError("no numeric observations after normalization")
            _atomic_save(merged, raw_stem)
            normalized, baseline_end = stitch_frozen_baseline(
                provider_normalized,
                spec,
            )
            normalized_frames.append(normalized)
            status_row = build_status(
                provider_normalized,
                spec,
                as_of=as_of,
                collected_at=collected_at,
            )
            status_row["baseline_end_date"] = baseline_end
            extension = normalized.loc[
                normalized["data_layer"] == "operational_provider"
            ]
            status_row["operational_start_date"] = (
                str(extension["date"].min()) if not extension.empty else ""
            )
            status_rows.append(
                status_row
            )
        except Exception as exc:
            message = str(exc)
            if spec.api_key_env and os.environ.get(spec.api_key_env):
                message = message.replace(os.environ[spec.api_key_env], "***")
            failed_status = build_status(
                    pd.DataFrame(),
                    spec,
                    as_of=as_of,
                    collected_at=collected_at,
                    error=message,
                )
            failed_status["baseline_end_date"] = ""
            failed_status["operational_start_date"] = ""
            status_rows.append(failed_status)

    status = pd.DataFrame(status_rows)
    long_frame = (
        pd.concat(normalized_frames, ignore_index=True)
        if normalized_frames
        else pd.DataFrame(
            columns=[
                "date",
                "series_id",
                "name",
                "value",
                "provider",
                "source_tier",
                "symbol",
                "data_layer",
            ]
        )
    )
    _atomic_save(long_frame, output_dir / "market_inputs_long")
    _atomic_save(status, output_dir / "_status")

    latest = (
        long_frame.sort_values("date")
        .groupby("series_id", as_index=False)
        .tail(1)
        .merge(status[["series_id", "status"]], on="series_id", how="left")
        .sort_values("series_id")
        .reset_index(drop=True)
    )
    _atomic_save(latest, output_dir / "latest_snapshot")
    return status, latest
