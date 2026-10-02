"""Current-only Nasdaq-100 universe ingestion with survivorship safeguards."""

from __future__ import annotations

from datetime import date
from typing import Any, Mapping

import pandas as pd

from src.nq.providers.base import HttpClient, ProviderError, response_json, utc_now


UNIVERSE_COLUMNS = [
    "ticker", "company_name", "sector", "industry", "index_weight",
    "weight_type", "as_of_date", "source", "source_role", "retrieved_at",
    "historical_membership_status", "historical_research_allowed",
    "current_dashboard_allowed", "quality_status", "notes",
]


def empty_universe() -> pd.DataFrame:
    return pd.DataFrame(columns=UNIVERSE_COLUMNS)


def _first(row: Mapping[str, Any], *names: str) -> Any:
    for name in names:
        if row.get(name) not in (None, ""):
            return row[name]
    return None


def parse_nasdaq_universe(
    payload: Mapping[str, Any],
    *,
    as_of: date,
    retrieved_at: str | None = None,
) -> pd.DataFrame:
    data = payload.get("data")
    if not isinstance(data, Mapping):
        raise ProviderError("Nasdaq universe response missing data object")
    raw_rows = data.get("rows")
    if raw_rows is None and isinstance(data.get("table"), Mapping):
        raw_rows = data["table"].get("rows")
    if not isinstance(raw_rows, list) or not raw_rows:
        raise ProviderError("Nasdaq universe response missing constituent rows")
    timestamp = retrieved_at or utc_now()
    rows: list[dict[str, Any]] = []
    for raw in raw_rows:
        if not isinstance(raw, Mapping):
            continue
        ticker = str(_first(raw, "symbol", "ticker") or "").strip().upper()
        if not ticker:
            continue
        raw_weight = _first(raw, "weight", "indexWeight", "index_weight")
        weight = pd.to_numeric(str(raw_weight).replace("%", ""), errors="coerce")
        if pd.notna(weight) and isinstance(raw_weight, str) and "%" in raw_weight:
            weight = float(weight) / 100.0
        rows.append(
            {
                "ticker": ticker,
                "company_name": _first(raw, "companyName", "company_name", "name") or "",
                "sector": _first(raw, "sector") or "",
                "industry": _first(raw, "industry") or "",
                "index_weight": float(weight) if pd.notna(weight) else pd.NA,
                "weight_type": "OFFICIAL_NDX_WEIGHT" if pd.notna(weight) else "UNAVAILABLE",
                "as_of_date": as_of.isoformat(),
                "source": "Nasdaq official public endpoint",
                "source_role": "OFFICIAL_CURRENT",
                "retrieved_at": timestamp,
                "historical_membership_status": "DEFERRED_SURVIVORSHIP_RISK",
                "historical_research_allowed": False,
                "current_dashboard_allowed": True,
                "quality_status": "OK",
                "notes": "Current membership only; must not be applied retrospectively.",
            }
        )
    result = pd.DataFrame(rows, columns=UNIVERSE_COLUMNS)
    if result.empty:
        raise ProviderError("Nasdaq universe response contained no usable symbols")
    if result["ticker"].duplicated().any():
        raise ProviderError("Nasdaq universe response contains duplicate symbols")
    return result.sort_values("ticker").reset_index(drop=True)


class NasdaqUniverseProvider:
    def __init__(self, url: str, *, client: HttpClient | None = None) -> None:
        self.url = url
        self.client = client or HttpClient()

    def fetch(self, as_of: date) -> pd.DataFrame:
        response = self.client.request(
            "GET",
            self.url,
            headers={
                "User-Agent": "Mozilla/5.0 NQResearch/1.0",
                "Accept": "application/json, text/plain, */*",
                "Origin": "https://www.nasdaq.com",
                "Referer": "https://www.nasdaq.com/",
            },
        )
        payload = response_json(response)
        if not isinstance(payload, Mapping):
            raise ProviderError("Nasdaq universe returned non-object JSON")
        return parse_nasdaq_universe(payload, as_of=as_of)
