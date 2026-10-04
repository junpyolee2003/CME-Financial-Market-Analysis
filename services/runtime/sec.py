"""Automatic SEC company-facts context for the current dashboard universe.

Only compact normalized latest metrics are persisted.  This avoids loading hundreds
of full Company Facts documents on every dashboard request.
"""
from __future__ import annotations

import json
import os
import time
import urllib.request
from datetime import datetime, timezone

from .store import RuntimeStateStore
from .universe import current_universe_records

CURRENT_PROXY_CIKS = {
    "AAPL": "0000320193",
    "MSFT": "0000789019",
    "NVDA": "0001045810",
    "AMZN": "0001018724",
    "META": "0001326801",
    "GOOGL": "0001652044",
    "GOOG": "0001652044",
    "AVGO": "0001730168",
    "TSLA": "0001318605",
}

CONCEPTS = {
    "revenue": [
        ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"),
        ("us-gaap", "Revenues"),
        ("us-gaap", "SalesRevenueNet"),
        ("ifrs-full", "Revenue"),
    ],
    "operating_income": [
        ("us-gaap", "OperatingIncomeLoss"),
        ("ifrs-full", "ProfitLossFromOperatingActivities"),
    ],
    "net_income": [
        ("us-gaap", "NetIncomeLoss"),
        ("ifrs-full", "ProfitLoss"),
    ],
    "diluted_eps": [
        ("us-gaap", "EarningsPerShareDiluted"),
        ("ifrs-full", "DilutedEarningsLossPerShare"),
    ],
    "cash": [
        ("us-gaap", "CashAndCashEquivalentsAtCarryingValue"),
        ("ifrs-full", "CashAndCashEquivalents"),
    ],
    "assets": [
        ("us-gaap", "Assets"),
        ("ifrs-full", "Assets"),
    ],
    "equity": [
        ("us-gaap", "StockholdersEquity"),
        ("ifrs-full", "Equity"),
    ],
    "shares_outstanding": [
        ("dei", "EntityCommonStockSharesOutstanding"),
        ("us-gaap", "CommonStockSharesOutstanding"),
    ],
}


def _normalize_ticker(value: str) -> str:
    return str(value or "").upper().replace(".", "-")


class SECCompanyFactsAdapter:
    provider_id = "sec"
    ticker_mapping_url = "https://www.sec.gov/files/company_tickers.json"

    def __init__(self, user_agent: str | None = None, store: RuntimeStateStore | None = None):
        self.user_agent = user_agent or os.getenv("SEC_USER_AGENT")
        self.store = store or RuntimeStateStore()

    def _request_json(self, url: str) -> dict:
        if not self.user_agent:
            raise RuntimeError("SEC_USER_AGENT_NOT_CONFIGURED")
        request = urllib.request.Request(
            url,
            headers={"User-Agent": self.user_agent, "Accept": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=45) as response:
            return json.load(response)

    def _mapping(self) -> dict[str, tuple[str, str]]:
        raw = self._request_json(self.ticker_mapping_url)
        mapping = {}
        for row in raw.values():
            ticker = _normalize_ticker(row.get("ticker"))
            cik = row.get("cik_str")
            if not ticker or cik is None:
                continue
            mapping[ticker] = (f"{int(cik):010d}", str(row.get("title") or ""))
        return mapping

    @staticmethod
    def _latest_metric(raw: dict, aliases: list[tuple[str, str]]) -> dict | None:
        facts = raw.get("facts") or {}
        candidates = []
        for taxonomy, concept in aliases:
            node = ((facts.get(taxonomy) or {}).get(concept) or {})
            for unit, rows in (node.get("units") or {}).items():
                for row in rows:
                    value = row.get("val")
                    end = row.get("end")
                    filed = row.get("filed")
                    if value is None or not end or not filed:
                        continue
                    candidates.append(
                        {
                            "concept": concept,
                            "taxonomy": taxonomy,
                            "value": value,
                            "unit": unit,
                            "period_end": end,
                            "filing_date": filed,
                            "form": row.get("form"),
                            "fiscal_year": row.get("fy"),
                            "fiscal_period": row.get("fp"),
                            "frame": row.get("frame"),
                        }
                    )
        if not candidates:
            return None
        latest = max(candidates, key=lambda row: (row["filing_date"], row["period_end"]))
        prior = None
        try:
            latest_fy = int(latest.get("fiscal_year"))
        except (TypeError, ValueError):
            latest_fy = None
        if latest_fy is not None and latest.get("fiscal_period"):
            eligible = [
                row for row in candidates
                if row.get("concept") == latest.get("concept")
                and row.get("unit") == latest.get("unit")
                and row.get("fiscal_period") == latest.get("fiscal_period")
                and str(row.get("fiscal_year")) == str(latest_fy - 1)
            ]
            if eligible:
                prior = max(eligible, key=lambda row: (row["filing_date"], row["period_end"]))
        result = dict(latest)
        result["prior_year_value"] = prior.get("value") if prior else None
        result["prior_period_end"] = prior.get("period_end") if prior else None
        current = latest.get("value")
        previous = prior.get("value") if prior else None
        result["yoy_change"] = (
            round(float(current) / float(previous) - 1.0, 12)
            if current is not None and previous is not None and float(previous) > 0
            else None
        )
        return result

    def fetch_company(self, ticker: str, cik: str, company_name: str = "") -> dict:
        raw = self._request_json(
            f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
        )
        retrieved = datetime.now(timezone.utc).isoformat()
        metrics = []
        for metric, aliases in CONCEPTS.items():
            item = self._latest_metric(raw, aliases)
            if item:
                metrics.append({"metric": metric, **item})
        if not metrics:
            raise ValueError(f"SEC_NO_SUPPORTED_METRICS:{ticker}")
        payload = {
            "schema_version": "1.0",
            "dataset_id": f"SEC_COMPANY_FACTS_{ticker}",
            "ticker": ticker,
            "cik": cik,
            "company_name": company_name or raw.get("entityName"),
            "provider": "SEC",
            "source_role": "CURRENT_PROXY_UNIVERSE_NOT_HISTORICAL_MEMBERSHIP",
            "retrieved_at": retrieved,
            "last_successful_update": retrieved,
            "entity_name": raw.get("entityName"),
            "metrics": metrics,
            "metric_count": len(metrics),
            "realtime_claim": False,
        }
        self.store.write("sec", payload["dataset_id"], payload)
        time.sleep(0.11)
        return payload

    def refresh_proxy(self, tickers: list[str] | None = None) -> list[dict]:
        if not self.user_agent:
            raise RuntimeError("SEC_USER_AGENT_NOT_CONFIGURED")
        universe = current_universe_records(self.store)
        names = {str(row.get("ticker") or "").upper(): str(row.get("company_name") or "") for row in universe}
        wanted = [str(x).upper() for x in (tickers or names or CURRENT_PROXY_CIKS)]
        mapping = self._mapping()
        output = []
        mapped = 0
        covered = 0
        for ticker in wanted:
            normalized = _normalize_ticker(ticker)
            cik_name = mapping.get(normalized)
            if cik_name is None and ticker in CURRENT_PROXY_CIKS:
                cik_name = (CURRENT_PROXY_CIKS[ticker], names.get(ticker, ""))
            if cik_name is None:
                output.append({"ticker": ticker, "status": "UNMAPPED"})
                continue
            mapped += 1
            cik, sec_name = cik_name
            try:
                self.fetch_company(ticker, cik, names.get(ticker) or sec_name)
                covered += 1
                output.append({"ticker": ticker, "status": "SUCCESS", "cik": cik})
            except Exception as exc:
                prior = self.store.read("sec", f"SEC_COMPANY_FACTS_{ticker}")
                output.append(
                    {
                        "ticker": ticker,
                        "status": "RETAINED_LAST_GOOD" if prior else "FAILED",
                        "error_type": type(exc).__name__,
                        "cik": cik,
                    }
                )
        stamp = datetime.now(timezone.utc).isoformat()
        failed_tickers=[row["ticker"] for row in output if row["status"] in {"FAILED","UNMAPPED"}]
        retained_tickers=[row["ticker"] for row in output if row["status"]=="RETAINED_LAST_GOOD"]
        summary = {
            "schema_version": "1.0",
            "dataset_id": "CURRENT_NDX_PROXY",
            "provider": "SEC Company Facts",
            "source_role": "CURRENT_PROXY_UNIVERSE_NOT_HISTORICAL_MEMBERSHIP",
            "universe_count": len(wanted),
            "mapped_count": mapped,
            "successful_refresh_count": covered,
            "failed_tickers": failed_tickers,
            "retained_stale_tickers": retained_tickers,
            "stale_retained_company_count": len(retained_tickers),
            "available_company_count": sum(
                self.store.read("sec", f"SEC_COMPANY_FACTS_{ticker}") is not None
                for ticker in wanted
            ),
            "mapping_coverage_pct": round(100.0 * mapped / max(1, len(wanted)), 1),
            "company_coverage_pct": round(
                100.0
                * sum(
                    self.store.read("sec", f"SEC_COMPANY_FACTS_{ticker}") is not None
                    for ticker in wanted
                )
                / max(1, len(wanted)),
                1,
            ),
            "retrieved_at": stamp,
            "last_attempt": stamp,
            "last_successful_update": stamp,
            "historical_index_aggregation_allowed": False,
            "current_dashboard_allowed": True,
        }
        self.store.write("sec_summary", "CURRENT_NDX_PROXY", summary)
        return output
