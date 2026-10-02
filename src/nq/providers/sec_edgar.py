"""SEC EDGAR ticker mapping and point-in-time companyfacts normalization."""

from __future__ import annotations

from datetime import datetime
import time
from typing import Any, Callable, Iterable, Mapping

import pandas as pd

from src.nq.providers.base import HttpClient, ProviderError, response_json, utc_now


SEC_FORMS = {"10-K", "10-Q", "20-F", "40-F", "10-K/A", "10-Q/A", "20-F/A", "40-F/A"}
FUNDAMENTAL_COLUMNS = [
    "ticker", "cik", "company", "form", "fiscal_year", "fiscal_period",
    "period_start", "period_end", "filing_date", "accepted_at", "available_at",
    "accession_number", "xbrl_concept", "unit", "raw_value",
    "normalized_metric", "source", "source_role", "point_in_time_safe",
    "backtest_allowed", "derivation_method", "retrieved_at",
]


class RequestLimiter:
    def __init__(
        self,
        requests_per_second: float = 4.0,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if requests_per_second <= 0:
            raise ValueError("requests_per_second must be positive")
        self.minimum_interval = 1.0 / requests_per_second
        self.clock = clock
        self.sleeper = sleeper
        self.last_request_at: float | None = None

    def wait(self) -> None:
        now = self.clock()
        if self.last_request_at is not None:
            remaining = self.minimum_interval - (now - self.last_request_at)
            if remaining > 0:
                self.sleeper(remaining)
                now = self.clock()
        self.last_request_at = now


def require_sec_user_agent(value: str | None) -> str:
    user_agent = (value or "").strip()
    if not user_agent:
        raise ProviderError("SEC_USER_AGENT is required by SEC fair-access policy")
    return user_agent


def normalize_ticker(value: str) -> str:
    return str(value).strip().upper().replace(".", "-")


def parse_sec_ticker_mapping(payload: Mapping[str, Any], retrieved_at: str | None = None) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    timestamp = retrieved_at or utc_now()
    for item in payload.values():
        if not isinstance(item, Mapping):
            continue
        ticker = normalize_ticker(str(item.get("ticker", "")))
        cik = item.get("cik_str")
        if not ticker or cik is None:
            continue
        rows.append(
            {
                "ticker": ticker,
                "cik": str(int(cik)).zfill(10),
                "company_name": str(item.get("title", "")).strip(),
                "mapping_source": "SEC company_tickers.json",
                "retrieved_at": timestamp,
            }
        )
    result = pd.DataFrame(rows, columns=["ticker", "cik", "company_name", "mapping_source", "retrieved_at"])
    if result.empty:
        raise ProviderError("SEC ticker mapping schema changed or returned no rows")
    return result.drop_duplicates("ticker", keep="first").sort_values("ticker").reset_index(drop=True)


def _availability(item: Mapping[str, Any]) -> tuple[object, bool]:
    accepted = item.get("accepted")
    filed = item.get("filed")
    value = accepted or filed
    if not value:
        return pd.NaT, False
    parsed = pd.to_datetime(value, errors="coerce", utc=True)
    return parsed, bool(pd.notna(parsed))


def normalize_companyfacts(
    payload: Mapping[str, Any],
    *,
    ticker: str,
    aliases: Mapping[str, Iterable[str]],
    retrieved_at: str | None = None,
) -> pd.DataFrame:
    facts = payload.get("facts", {})
    us_gaap = facts.get("us-gaap", {}) if isinstance(facts, Mapping) else {}
    if not isinstance(us_gaap, Mapping):
        raise ProviderError("SEC companyfacts missing us-gaap facts")
    cik = str(payload.get("cik", "")).zfill(10)
    company = str(payload.get("entityName", ""))
    timestamp = retrieved_at or utc_now()
    rows: list[dict[str, Any]] = []
    for metric, concepts in aliases.items():
        for alias_rank, concept in enumerate(concepts):
            fact = us_gaap.get(concept)
            if not isinstance(fact, Mapping):
                continue
            units = fact.get("units", {})
            if not isinstance(units, Mapping):
                continue
            for unit, observations in units.items():
                if not isinstance(observations, list):
                    continue
                for item in observations:
                    if not isinstance(item, Mapping) or item.get("form") not in SEC_FORMS:
                        continue
                    available_at, pit_safe = _availability(item)
                    raw_value = pd.to_numeric(item.get("val"), errors="coerce")
                    if pd.isna(raw_value):
                        continue
                    rows.append(
                        {
                            "ticker": normalize_ticker(ticker),
                            "cik": cik,
                            "company": company,
                            "form": item.get("form"),
                            "fiscal_year": item.get("fy"),
                            "fiscal_period": item.get("fp"),
                            "period_start": pd.to_datetime(item.get("start"), errors="coerce"),
                            "period_end": pd.to_datetime(item.get("end"), errors="coerce"),
                            "filing_date": pd.to_datetime(item.get("filed"), errors="coerce"),
                            "accepted_at": pd.to_datetime(item.get("accepted"), errors="coerce", utc=True),
                            "available_at": available_at,
                            "accession_number": item.get("accn"),
                            "xbrl_concept": concept,
                            "unit": unit,
                            "raw_value": float(raw_value),
                            "normalized_metric": metric,
                            "source": "SEC EDGAR companyfacts",
                            "source_role": "PRIMARY_REPORTED_FUNDAMENTALS",
                            "point_in_time_safe": pit_safe,
                            "backtest_allowed": pit_safe,
                            "derivation_method": "REPORTED_XBRL",
                            "retrieved_at": timestamp,
                            "_alias_rank": alias_rank,
                        }
                    )
    result = pd.DataFrame(rows)
    if result.empty:
        return pd.DataFrame(columns=FUNDAMENTAL_COLUMNS)
    result = result.sort_values(
        ["ticker", "normalized_metric", "period_end", "available_at", "_alias_rank", "filing_date"],
        ascending=[True, True, True, True, True, False],
        na_position="last",
    )
    result = result.drop_duplicates(
        ["ticker", "normalized_metric", "period_start", "period_end", "available_at", "unit"],
        keep="first",
    )
    return result[FUNDAMENTAL_COLUMNS].reset_index(drop=True)


def derive_free_cash_flow(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=FUNDAMENTAL_COLUMNS)
    keys = ["ticker", "cik", "company", "fiscal_year", "fiscal_period", "period_start", "period_end", "unit"]
    operating = frame.loc[frame["normalized_metric"].eq("operating_cash_flow")].copy()
    capex = frame.loc[frame["normalized_metric"].eq("capital_expenditures")].copy()
    paired = operating.merge(capex, on=keys, suffixes=("_ocf", "_capex"), how="inner")
    rows: list[dict[str, Any]] = []
    for row in paired.itertuples(index=False):
        ocf_available = pd.Timestamp(row.available_at_ocf)
        capex_available = pd.Timestamp(row.available_at_capex)
        available = max(ocf_available, capex_available)
        safe = bool(row.point_in_time_safe_ocf and row.point_in_time_safe_capex)
        rows.append(
            {
                "ticker": row.ticker, "cik": row.cik, "company": row.company,
                "form": row.form_ocf, "fiscal_year": row.fiscal_year,
                "fiscal_period": row.fiscal_period, "period_start": row.period_start,
                "period_end": row.period_end,
                "filing_date": max(pd.Timestamp(row.filing_date_ocf), pd.Timestamp(row.filing_date_capex)),
                "accepted_at": available, "available_at": available,
                "accession_number": f"{row.accession_number_ocf}|{row.accession_number_capex}",
                "xbrl_concept": f"{row.xbrl_concept_ocf}-{row.xbrl_concept_capex}",
                "unit": row.unit,
                "raw_value": float(row.raw_value_ocf - row.raw_value_capex),
                "normalized_metric": "free_cash_flow",
                "source": "SEC EDGAR companyfacts",
                "source_role": "DERIVED_REPORTED_FUNDAMENTALS",
                "point_in_time_safe": safe, "backtest_allowed": safe,
                "derivation_method": "operating_cash_flow_minus_capital_expenditures",
                "retrieved_at": max(str(row.retrieved_at_ocf), str(row.retrieved_at_capex)),
            }
        )
    return pd.DataFrame(rows, columns=FUNDAMENTAL_COLUMNS)


class SecEdgarProvider:
    def __init__(
        self,
        user_agent: str | None,
        *,
        client: HttpClient | None = None,
        limiter: RequestLimiter | None = None,
    ) -> None:
        self.user_agent = require_sec_user_agent(user_agent)
        self.client = client or HttpClient()
        self.limiter = limiter or RequestLimiter()

    def get_json(self, url: str) -> Mapping[str, Any]:
        self.limiter.wait()
        response = self.client.request("GET", url, headers={"User-Agent": self.user_agent, "Accept-Encoding": "gzip, deflate"})
        payload = response_json(response)
        if not isinstance(payload, Mapping):
            raise ProviderError("SEC returned a non-object JSON payload")
        return payload
