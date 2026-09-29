"""Provider refreshes run only in the worker, never during a UI rerender."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from io import BytesIO
import json
import os
from pathlib import Path
import time
from zoneinfo import ZoneInfo
from urllib.parse import urlencode

import numpy as np
import pandas as pd

from src.dashboard.common import (
    ROOT, clean_series, completed_cutoff, read_json, read_table, save_json, save_table, utc_now,
)
from src.operations.market_inputs import SeriesSpec, FETCHERS, _request_bytes, load_env_file
from src.operations.manual_inputs import load_specs, refresh_manual_inputs
from src.operations.alfred_calendar import (
    AlfredSeriesSpec, fetch_all_releases, build_calendar,
)


def load_secrets(config: dict) -> None:
    if config.get("mode") == "viewer":
        raise PermissionError("열람 전용 모드에서는 API 키를 읽거나 수집할 수 없습니다.")
    for path in config["env_files"]:
        load_env_file(ROOT / path)


def source_spec(key: str, item: dict) -> SeriesSpec:
    provider, symbol = item["provider"], item["symbol"]
    url = item.get("source_url", "https://api.stlouisfed.org/fred/series/observations"
                   if provider == "fred" else f"https://finance.yahoo.com/quote/{symbol}/history/")
    return SeriesSpec(
        key, item["name"], provider, symbol, "provider", url, date(1776, 7, 4)
        if provider == "fred" else date(1970, 1, 1),
        item.get("date_column", "date"), item.get("value_column", "value" if provider == "fred" else "close"),
        ROOT / item.get("seed", "data/raw/frozen_baseline/absent.csv"),
        int(item.get("max_weekdays", 3)), item.get("description", ""),
        "FRED_API_KEY" if provider == "fred" else ("EODHD_API_KEY" if provider == "eodhd" else None),
    )


def fred_metadata(symbol: str) -> dict:
    key = os.environ.get("FRED_API_KEY", "")
    if not key:
        raise ValueError("FRED_API_KEY 설정 필요")
    query = urlencode({"series_id": symbol, "api_key": key, "file_type": "json"})
    body = json.loads(_request_bytes("https://api.stlouisfed.org/fred/series?" + query))
    rows = body.get("seriess", [])
    if len(rows) != 1 or rows[0]["id"] != symbol:
        raise ValueError(f"FRED 시리즈 확인 실패: {symbol}")
    return rows[0]


def fetch_source(key: str, item: dict, as_of: date, start: date, metadata: dict) -> tuple[pd.DataFrame, dict]:
    spec = source_spec(key, item)
    if spec.provider == "fred":
        info = fred_metadata(spec.symbol)
        if info.get("frequency_short") != item.get("frequency", "D"):
            raise ValueError("FRED 빈도가 설정과 다름: " + str(info.get("frequency_short")))
        query = urlencode({"series_id": spec.symbol, "api_key": os.environ["FRED_API_KEY"],
            "file_type": "json", "observation_start": start.isoformat(),
            "observation_end": as_of.isoformat(), "realtime_start": as_of.isoformat(),
            "realtime_end": as_of.isoformat(), "limit": 100000})
        body = json.loads(_request_bytes(spec.source_url + "?" + query))
        frame = pd.DataFrame(body.get("observations", []))
        if int(body.get("count", 0)) > len(frame):
            raise ValueError("FRED 결과가 페이지 한도를 초과함; 자동으로 불완전 저장하지 않음")
        return frame, info
    if spec.provider == "yfinance":
        import yfinance as yf
        if not metadata:
            ticker = yf.Ticker(spec.symbol)
            ticker.history(period="1mo", auto_adjust=False)
            observed = ticker.get_history_metadata()
            metadata = {k: observed.get(k) for k in ("symbol", "instrumentType", "exchangeName", "longName", "shortName", "currency", "exchangeTimezoneName")}
            if metadata.get("symbol") != spec.symbol:
                raise ValueError("Yahoo ticker metadata 불일치")
        return FETCHERS[spec.provider](spec, start, as_of), metadata
    frame = FETCHERS[spec.provider](spec, start, as_of)
    return frame, {"symbol": spec.symbol, "source_url": spec.source_url, "columns": list(frame.columns)}


def normalize_source(frame: pd.DataFrame, item: dict) -> pd.DataFrame:
    spec = source_spec("temporary", item)
    value = ("adjusted_close" if "adjusted_close" in frame else "adj_close") if item.get("adjusted") else spec.value_column
    normalized = clean_series(frame, spec.date_column, value)
    if "close" in frame:
        close = clean_series(frame, spec.date_column, "close").rename(columns={"value": "raw_close"})
        normalized = normalized.merge(close, on="date", how="left", validate="one_to_one")
    return normalized


def seed_source(config: dict, item: dict) -> pd.DataFrame:
    """Read original files only; they are never refreshed or overwritten here."""
    relative = item.get("seed")
    if not relative and item["provider"] == "fred":
        relative = f"data/raw/fred/{item['symbol']}.csv"
    if not relative:
        return pd.DataFrame(columns=["date", "value"])
    for root in (ROOT, config["collector_root"]):
        path = root / relative
        if path.exists():
            frame = pd.read_csv(path, encoding="utf-8-sig")
            value_col = next((c for c in ("value", "Close", "close", "SKEW") if c in frame), None)
            date_col = next((c for c in ("date", "Date", "DATE") if c in frame), None)
            if value_col and date_col:
                return clean_series(frame, date_col, value_col)
    return pd.DataFrame(columns=["date", "value"])


def source_health(frame: pd.DataFrame, item: dict, cutoff: date) -> tuple[str, str]:
    valid = frame.dropna(subset=["value"])
    valid = valid.loc[pd.to_datetime(valid["date"]).dt.date <= cutoff]
    if valid.empty:
        return "missing", "유효한 관측 없음"
    last = pd.Timestamp(valid["date"].max()).date()
    if item.get("frequency", "D") == "D":
        age = int(np.busday_count(last + timedelta(days=1), cutoff + timedelta(days=1)))
        limit = int(item.get("max_weekdays", 3))
        return ("ok", "") if age <= limit else ("stale", f"{age} 평일 지연 (허용 {limit})")
    # Quarterly reference dates in FRED are quarter starts; use period end for freshness.
    if item.get("frequency") == "Q":
        last = pd.Period(last, freq="Q").end_time.date()
    age = (cutoff - last).days
    limit = int(item.get("max_days", 75))
    return ("ok", "") if age <= limit else ("stale", f"기준기간 {age}일 경과 (허용 {limit})")


def refresh_sources(config: dict, as_of: date, run_dir: Path, *, full=False, progress=print) -> pd.DataFrame:
    load_secrets(config)
    cache = config["cache_root"]
    completed = completed_cutoff(as_of)
    rows = []
    manual_specs, _ = load_specs(ROOT / "config/manual_inputs_v1.yaml")
    manual_status, _ = refresh_manual_inputs(manual_specs, output_dir=run_dir / "manual", as_of=completed)
    manual_long = read_table(run_dir / "manual/manual_inputs_long")
    for number, (key, item) in enumerate(config["sources"].items(), 1):
        progress(f"[{number}/{len(config['sources'])}] {item['name']}")
        stem = cache / "series" / key
        existing = read_table(stem)
        if existing.empty:
            existing = seed_source(config, item)
        cutoff = completed if item.get("frequency", "D") == "D" else min(as_of, datetime.now(ZoneInfo("America/New_York")).date())
        normalized = existing.copy()
        info_path = cache / "metadata" / f"{key}.json"
        meta = read_json(info_path, {})
        if not isinstance(meta, dict):
            meta = {}
        error, collected = "", utc_now()
        try:
            if item["provider"] == "manual":
                status_row = manual_status.loc[manual_status.series_id == item["symbol"]].iloc[0]
                subset = manual_long.loc[manual_long.series_id == item["symbol"]]
                normalized = clean_series(subset)
                state, message = str(status_row["status"]), str(status_row.get("message", ""))
                meta = {"expected_reference_month": str(status_row.get("expected_reference_month", "")),
                        "source_url": "", "units": "Index", "frequency": "Monthly"}
            else:
                spec = source_spec(key, item)
                # ETF adjusted histories are replaced together, since distributions rescale old prices.
                complete_history = full or existing.empty or item.get("adjusted") or item["provider"] == "fred"
                start = spec.start_date if complete_history else max(spec.start_date,
                    pd.Timestamp(existing["date"].max()).date() - timedelta(days=14))
                raw, meta = fetch_source(key, item, cutoff, start, meta)
                if raw.empty:
                    raise ValueError("원천 응답에 관측이 없음")
                save_table(raw, run_dir / "raw" / key)
                fresh = normalize_source(raw, item)
                if fresh["value"].notna().sum() == 0:
                    raise ValueError("수치 관측 없음")
                if item.get("adjusted"):
                    normalized = fresh
                else:
                    normalized = (pd.concat([existing, fresh], ignore_index=True) if not existing.empty else fresh).drop_duplicates("date", keep="last")
                state, message = source_health(normalized, item, cutoff)
            normalized["date"] = pd.to_datetime(normalized["date"])
            normalized = normalized.loc[normalized.date.dt.date <= cutoff].sort_values("date").reset_index(drop=True)
            save_table(normalized, stem)
            save_json(meta, info_path)
            save_json(meta, run_dir / "metadata" / f"{key}.json")
        except Exception as exc:
            error = str(exc)
            for secret_name in ("FRED_API_KEY", "EODHD_API_KEY"):
                secret = os.environ.get(secret_name)
                if secret:
                    error = error.replace(secret, "[redacted]")
            state, message = "failed", error
        # Failed downloads retain previous values for viewing, never mark them fresh.
        normalized["date"] = pd.to_datetime(normalized["date"])
        normalized = normalized.loc[normalized.date.dt.date <= cutoff]
        if not normalized.empty:
            save_table(normalized, run_dir / "series" / key)
        valid = normalized.dropna(subset=["value"])
        rows.append({"series_id": key, "name": item["name"], "provider": item["provider"],
            "symbol": item["symbol"], "frequency": item.get("frequency", "D"),
            "units": str(meta.get("units", item["unit"])), "status": state, "message": message,
            "as_of": str(as_of), "cutoff": str(cutoff), "collected_at": collected,
            "start_date": str(valid.date.min().date()) if not valid.empty else "",
            "end_date": str(valid.date.max().date()) if not valid.empty else "",
            "n_obs": len(valid), "model_input": bool(item.get("model")),
            "source_url": item.get("source_url", f"https://fred.stlouisfed.org/series/{item['symbol']}"
              if item["provider"] == "fred" else (f"https://finance.yahoo.com/quote/{item['symbol']}/" if item["provider"] == "yfinance" else "")),
            "expected_reference_month": meta.get("expected_reference_month", "")})
        time.sleep(0.25)
    status = pd.DataFrame(rows)
    save_table(status, run_dir / "status")
    return status


def refresh_vintages(config: dict, as_of: date, run_dir: Path, progress=print) -> pd.DataFrame:
    """Actual model IDs plus original ALFRED release-calendar targets, no proxies."""
    import yaml
    original = yaml.safe_load((ROOT / "config/alfred_calendar_v1.yaml").read_text(encoding="utf-8"))["series"]
    specs = {symbol: AlfredSeriesSpec(symbol, spec["frequency"], spec["release_time_note"]) for symbol, spec in original.items()}
    for item in config["sources"].values():
        if item.get("model") and item["provider"] == "fred" and item.get("frequency", "D") != "D":
            specs[item["symbol"]] = AlfredSeriesSpec(item["symbol"], item["frequency"], "08:30 ET (convention; not ALFRED metadata)")
    statuses, calendars = [], []
    for symbol, spec in specs.items():
        progress(f"ALFRED {symbol}: 발표일·빈티지 갱신")
        try:
            key = os.environ.get("FRED_API_KEY", "")
            if not key:
                raise ValueError("FRED_API_KEY 설정 필요")
            vintage_cutoff = min(as_of, datetime.now(ZoneInfo("America/New_York")).date())
            raw = fetch_all_releases(spec, api_url="https://api.stlouisfed.org/fred/series/observations", api_key=key, as_of=vintage_cutoff)
            if raw.empty:
                raise ValueError("빈티지 응답이 비어 있음")
            save_table(raw, run_dir / "vintages" / symbol)
            calendar = build_calendar(spec, raw, collected_at=utc_now())
            calendars.append(calendar)
            statuses.append({"series_id": symbol, "status": "ok", "message": "", "as_of": str(as_of)})
        except Exception as exc:
            message = str(exc)
            if os.environ.get("FRED_API_KEY"):
                message = message.replace(os.environ["FRED_API_KEY"], "[redacted]")
            statuses.append({"series_id": symbol, "status": "failed", "message": message, "as_of": str(as_of)})
        time.sleep(0.6)
    result = pd.DataFrame(statuses)
    save_table(result, run_dir / "vintage_status")
    if calendars:
        save_table(pd.concat(calendars, ignore_index=True), run_dir / "release_calendar")
    return result
