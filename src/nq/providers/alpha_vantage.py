"""Rate-budgeted Alpha Vantage earnings and estimates infrastructure."""

from __future__ import annotations

from datetime import date
from io import StringIO
import csv
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

import pandas as pd

from src.nq.providers.base import ProviderError, atomic_json, utc_now


PIT_CLASSIFICATION = {
    "reportedEPS": "PIT_SAFE",
    "surprise": "PIT_SAFE",
    "surprisePercentage": "PIT_SAFE",
    "estimatedEPS": "UNCLEAR_PIT",
    "epsEstimate": "CURRENT_ONLY",
    "revenueEstimate": "CURRENT_ONLY",
    "analystCount": "CURRENT_ONLY",
    "revision": "UNCLEAR_PIT",
}
REPORTED_EARNINGS_COLUMNS = [
    "symbol", "fiscal_period", "report_date", "session", "reported_eps",
    "estimated_eps", "raw_surprise", "surprise_pct", "source",
    "available_at", "point_in_time_status",
]
CURRENT_ESTIMATE_COLUMNS = [
    "symbol", "horizon", "fiscal_period", "forward_eps", "forward_revenue",
    "analyst_count", "source", "retrieved_at", "point_in_time_status",
]


def classify_alpha_payload(payload: Any) -> str:
    if payload is None or payload == "":
        return "SCHEMA_CHANGED"
    if isinstance(payload, Mapping):
        keys = {str(key).lower() for key in payload}
        if "note" in keys or "information" in keys:
            text = " ".join(str(value).lower() for value in payload.values())
            if "rate" in text or "frequency" in text or "limit" in text:
                return "RATE_LIMITED"
        if "error message" in keys:
            return "AUTH_FAILED"
        return "OK"
    if isinstance(payload, str):
        text = payload.lower()
        if "thank you for using alpha vantage" in text or "rate limit" in text:
            return "RATE_LIMITED"
        if "error" in text and "api key" in text:
            return "AUTH_FAILED"
        return "OK" if text.strip() else "SCHEMA_CHANGED"
    return "SCHEMA_CHANGED"


def normalize_earnings_calendar_csv(
    payload: str,
    *,
    allowed_symbols: set[str],
    retrieved_at: str | None = None,
) -> pd.DataFrame:
    text = payload.strip()
    if not text:
        return pd.DataFrame(columns=["symbol", "company", "report_date", "fiscal_period", "estimate", "currency", "source", "source_role", "retrieved_at", "point_in_time_status"])
    if classify_alpha_payload(text) in {"RATE_LIMITED", "AUTH_FAILED"}:
        raise ProviderError(f"Alpha Vantage response status: {classify_alpha_payload(text)}")
    try:
        reader = csv.DictReader(StringIO(text))
        if not {"symbol", "reportDate"}.issubset(set(reader.fieldnames or [])):
            raise ProviderError("Alpha Vantage earnings calendar schema changed")
        rows = list(reader)
    except csv.Error as exc:
        raise ProviderError("Alpha Vantage earnings calendar CSV is malformed") from exc
    timestamp = retrieved_at or utc_now()
    normalized: list[dict[str, Any]] = []
    for row in rows:
        symbol = str(row.get("symbol", "")).upper().strip()
        if symbol not in allowed_symbols:
            continue
        report_date = pd.to_datetime(row.get("reportDate"), errors="coerce")
        if pd.isna(report_date):
            continue
        normalized.append(
            {
                "symbol": symbol,
                "company": row.get("name") or row.get("company") or "",
                "report_date": report_date.date().isoformat(),
                "fiscal_period": row.get("fiscalDateEnding") or "",
                "estimate": pd.to_numeric(row.get("estimate"), errors="coerce"),
                "currency": row.get("currency") or "",
                "source": "Alpha Vantage EARNINGS_CALENDAR",
                "source_role": "SECONDARY_EARNINGS_CALENDAR",
                "retrieved_at": timestamp,
                "point_in_time_status": "CURRENT_ONLY",
            }
        )
    return pd.DataFrame(normalized)


class AlphaVantageQueue:
    """Persistent resumable symbol queue with an explicit daily budget."""

    def __init__(self, path: Path, *, daily_budget: int = 20) -> None:
        if daily_budget < 0:
            raise ValueError("daily_budget must be non-negative")
        self.path = path
        self.daily_budget = daily_budget
        self.state = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"pending": [], "completed": [], "usage": {}, "last_attempt": {}, "status": {}, "updated_at": None}
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ProviderError("Alpha Vantage queue state is malformed") from exc
        if not isinstance(value, dict):
            raise ProviderError("Alpha Vantage queue state has invalid schema")
        return {
            "pending": list(value.get("pending", [])),
            "completed": list(value.get("completed", [])),
            "usage": dict(value.get("usage", {})),
            "last_attempt": dict(value.get("last_attempt", {})),
            "status": dict(value.get("status", {})),
            "updated_at": value.get("updated_at"),
        }

    def add_symbols(self, symbols: Iterable[str]) -> None:
        completed = set(self.state["completed"])
        pending = list(self.state["pending"])
        known = set(pending) | completed
        for symbol in sorted({str(value).upper().strip() for value in symbols if str(value).strip()}):
            if symbol not in known:
                pending.append(symbol)
                known.add(symbol)
        self.state["pending"] = pending
        self.save()

    def sync_symbols(self, symbols: Iterable[str]) -> None:
        governed = {str(value).upper().strip() for value in symbols if str(value).strip()}
        self.state["pending"] = [value for value in self.state["pending"] if value in governed]
        self.state["completed"] = [value for value in self.state["completed"] if value in governed]
        self.add_symbols(governed)

    def remaining_calls(self, as_of: date) -> int:
        key = as_of.isoformat()
        used = int(self.state["usage"].get(key, 0))
        return max(0, self.daily_budget - used)

    def next_batch(self, as_of: date, *, calls_per_symbol: int = 1) -> list[str]:
        if calls_per_symbol <= 0:
            raise ValueError("calls_per_symbol must be positive")
        count = self.remaining_calls(as_of) // calls_per_symbol
        return list(self.state["pending"][:count])

    def record_attempt(self, symbol: str, as_of: date, status: str, *, calls: int = 1) -> None:
        normalized = symbol.upper().strip()
        key = as_of.isoformat()
        self.state["usage"][key] = int(self.state["usage"].get(key, 0)) + max(0, int(calls))
        self.state["last_attempt"][normalized] = utc_now()
        self.state["status"][normalized] = status
        self.save()

    def mark_completed(self, symbol: str, as_of: date, *, calls: int = 1) -> None:
        normalized = symbol.upper().strip()
        self.state["pending"] = [value for value in self.state["pending"] if value != normalized]
        if normalized not in self.state["completed"]:
            self.state["completed"].append(normalized)
        self.state["status"][normalized] = "COMPLETED"
        if calls:
            key = as_of.isoformat()
            self.state["usage"][key] = int(self.state["usage"].get(key, 0)) + max(0, int(calls))
        self.save()

    def save(self) -> None:
        self.state["updated_at"] = utc_now()
        atomic_json(self.state, self.path)


def _alpha_schema_valid(function: str, payload: Mapping[str, Any]) -> bool:
    if function == "EARNINGS":
        return isinstance(payload.get("quarterlyEarnings"), list) or isinstance(payload.get("annualEarnings"), list)
    if function == "EARNINGS_ESTIMATES":
        return isinstance(payload.get("quarterlyEarningsEstimates"), list) or isinstance(payload.get("annualEarningsEstimates"), list)
    return False


def _read_fresh_cache(path: Path, *, as_of: date, max_age_days: int = 1) -> Mapping[str, Any] | None:
    if not path.exists():
        return None
    try:
        wrapper = json.loads(path.read_text(encoding="utf-8"))
        retrieved = pd.Timestamp(wrapper["retrieved_at"]).date()
        payload = wrapper["payload"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None
    age = (as_of - retrieved).days
    return payload if 0 <= age <= max_age_days and isinstance(payload, Mapping) else None


def normalize_reported_earnings(payload: Mapping[str, Any]) -> pd.DataFrame:
    symbol = str(payload.get("symbol", "")).upper().strip()
    rows: list[dict[str, Any]] = []
    for item in payload.get("quarterlyEarnings", []):
        if not isinstance(item, Mapping):
            continue
        report_date = pd.to_datetime(item.get("reportedDate"), errors="coerce")
        if not symbol or pd.isna(report_date):
            continue
        actual = pd.to_numeric(item.get("reportedEPS"), errors="coerce")
        estimate = pd.to_numeric(item.get("estimatedEPS"), errors="coerce")
        surprise = pd.to_numeric(item.get("surprise"), errors="coerce")
        surprise_pct = pd.to_numeric(item.get("surprisePercentage"), errors="coerce")
        report_time = str(item.get("reportTime", "")).lower()
        session = "BEFORE_MARKET" if "pre" in report_time else "AFTER_MARKET" if "post" in report_time else ""
        rows.append({
            "symbol": symbol,
            "fiscal_period": str(item.get("fiscalDateEnding", "")),
            "report_date": report_date.date().isoformat(),
            "session": session,
            "reported_eps": float(actual) if pd.notna(actual) else None,
            "estimated_eps": float(estimate) if pd.notna(estimate) else None,
            "raw_surprise": float(surprise) if pd.notna(surprise) else None,
            "surprise_pct": float(surprise_pct) / 100.0 if pd.notna(surprise_pct) else None,
            "source": "Alpha Vantage EARNINGS",
            "available_at": report_date.tz_localize("UTC").isoformat(),
            "point_in_time_status": "PIT_SAFE",
        })
    return pd.DataFrame(rows, columns=REPORTED_EARNINGS_COLUMNS)


def normalize_current_estimates(payload: Mapping[str, Any], *, retrieved_at: str) -> pd.DataFrame:
    symbol = str(payload.get("symbol", "")).upper().strip()
    rows: list[dict[str, Any]] = []
    for horizon, key in (("QUARTERLY", "quarterlyEarningsEstimates"), ("ANNUAL", "annualEarningsEstimates")):
        for item in payload.get(key, []):
            if not isinstance(item, Mapping):
                continue
            rows.append({
                "symbol": symbol,
                "horizon": horizon,
                "fiscal_period": str(item.get("fiscalDateEnding") or item.get("date") or ""),
                "forward_eps": pd.to_numeric(item.get("estimatedEPS") or item.get("epsEstimate"), errors="coerce"),
                "forward_revenue": pd.to_numeric(item.get("estimatedRevenue") or item.get("revenueEstimate"), errors="coerce"),
                "analyst_count": pd.to_numeric(item.get("numberAnalysts") or item.get("analystCount"), errors="coerce"),
                "source": "Alpha Vantage EARNINGS_ESTIMATES",
                "retrieved_at": retrieved_at,
                "point_in_time_status": "CURRENT_ONLY",
            })
    return pd.DataFrame(rows, columns=CURRENT_ESTIMATE_COLUMNS)


def collect_alpha_symbol_queue(
    queue: AlphaVantageQueue,
    *,
    endpoint: str,
    api_key: str,
    cache_root: Path,
    as_of: date,
    client: Any,
    retrieved_at: str,
    symbols: Iterable[str],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Execute resumable EARNINGS and EARNINGS_ESTIMATES calls within budget."""

    governed_symbols = sorted({str(symbol).upper().strip() for symbol in symbols if str(symbol).strip()})
    for symbol in list(queue.state["completed"]):
        if symbol not in governed_symbols:
            continue
        fresh = all(
            _read_fresh_cache(cache_root / function.lower() / f"{symbol}.json", as_of=as_of) is not None
            for function in ("EARNINGS", "EARNINGS_ESTIMATES")
        )
        if not fresh:
            queue.state["completed"] = [value for value in queue.state["completed"] if value != symbol]
            if symbol not in queue.state["pending"]:
                queue.state["pending"].append(symbol)
    queue.save()
    queue.sync_symbols(governed_symbols)
    reported_frames: list[pd.DataFrame] = []
    estimate_frames: list[pd.DataFrame] = []
    halt_queue = False
    candidates = [symbol for symbol in governed_symbols if symbol in set(queue.state["pending"]) | set(queue.state["completed"])]
    for symbol in candidates:
        payloads: dict[str, Mapping[str, Any]] = {}
        missing: list[tuple[str, Path]] = []
        for function in ("EARNINGS", "EARNINGS_ESTIMATES"):
            cache_path = cache_root / function.lower() / f"{symbol}.json"
            cached = _read_fresh_cache(cache_path, as_of=as_of)
            if cached is not None and _alpha_schema_valid(function, cached):
                payloads[function] = cached
            else:
                missing.append((function, cache_path))
        if queue.remaining_calls(as_of) < len(missing):
            continue
        failed = False
        for function, cache_path in missing:
            try:
                response = client.request(
                    "GET", endpoint,
                    params={"function": function, "symbol": symbol, "apikey": api_key},
                )
            except Exception:
                queue.record_attempt(symbol, as_of, "NETWORK_FAILED")
                failed = True
                break
            try:
                payload = response.json()
            except (ValueError, json.JSONDecodeError):
                queue.record_attempt(symbol, as_of, "SCHEMA_CHANGED")
                failed = True
                break
            status = classify_alpha_payload(payload)
            if status == "OK" and (not isinstance(payload, Mapping) or not _alpha_schema_valid(function, payload)):
                status = "SCHEMA_CHANGED"
            queue.record_attempt(symbol, as_of, status)
            if status != "OK":
                failed = True
                halt_queue = status in {"RATE_LIMITED", "AUTH_FAILED"}
                break
            payloads[function] = payload
            atomic_json({"retrieved_at": retrieved_at, "payload": payload}, cache_path)
        if failed or set(payloads) != {"EARNINGS", "EARNINGS_ESTIMATES"}:
            if halt_queue:
                break
            continue
        queue.mark_completed(symbol, as_of, calls=0)
        reported = normalize_reported_earnings(payloads["EARNINGS"])
        if not reported.empty:
            reported_dates = pd.to_datetime(reported["report_date"], errors="coerce").dt.date
            reported = reported.loc[reported_dates.le(as_of)].reset_index(drop=True)
        reported_frames.append(reported)
        estimate_frames.append(normalize_current_estimates(payloads["EARNINGS_ESTIMATES"], retrieved_at=retrieved_at))
    reported = pd.concat(reported_frames, ignore_index=True) if reported_frames else pd.DataFrame(columns=REPORTED_EARNINGS_COLUMNS)
    estimates = pd.concat(estimate_frames, ignore_index=True) if estimate_frames else pd.DataFrame(columns=CURRENT_ESTIMATE_COLUMNS)
    return reported, estimates
