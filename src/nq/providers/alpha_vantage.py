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
            return {"pending": [], "completed": [], "usage": {}, "updated_at": None}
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

    def next_batch(self, as_of: date) -> list[str]:
        key = as_of.isoformat()
        used = int(self.state["usage"].get(key, 0))
        remaining = max(0, self.daily_budget - used)
        return list(self.state["pending"][:remaining])

    def mark_completed(self, symbol: str, as_of: date) -> None:
        normalized = symbol.upper().strip()
        self.state["pending"] = [value for value in self.state["pending"] if value != normalized]
        if normalized not in self.state["completed"]:
            self.state["completed"].append(normalized)
        key = as_of.isoformat()
        self.state["usage"][key] = int(self.state["usage"].get(key, 0)) + 1
        self.save()

    def save(self) -> None:
        self.state["updated_at"] = utc_now()
        atomic_json(self.state, self.path)
