"""Fundamental feature normalization, current snapshots, and PIT safeguards."""

from __future__ import annotations

from datetime import date
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd

from src.nq.providers.sec_edgar import FUNDAMENTAL_COLUMNS


CURRENT_SNAPSHOT_COLUMNS = [
    "ticker", "company", "latest_revenue", "revenue_yoy", "latest_eps", "eps_yoy",
    "operating_margin", "operating_margin_change", "net_margin", "operating_cash_flow",
    "capex", "free_cash_flow", "fcf_yoy", "shares_outstanding",
    "shares_outstanding_yoy", "latest_report_period", "latest_filing_date",
    "forward_eps", "forward_revenue", "recent_eps_surprise", "recent_eps_revision",
    "coverage_status", "source", "point_in_time_status",
]


def enforce_survivorship_guard(*, historical_membership_available: bool, operation: str) -> None:
    if not historical_membership_available and operation == "historical_index_aggregation":
        raise ValueError("BLOCKED / DEFERRED_SURVIVORSHIP_RISK: current constituents cannot be applied retrospectively")


def validate_fundamentals(frame: pd.DataFrame, *, as_of: date) -> pd.DataFrame:
    columns = ["ticker", "normalized_metric", "severity", "flag", "notes"]
    if frame.empty:
        return pd.DataFrame(columns=columns)
    flags: list[dict[str, str]] = []
    duplicate = frame.duplicated(
        ["ticker", "normalized_metric", "period_start", "period_end", "available_at", "unit"],
        keep=False,
    )
    for row in frame.loc[duplicate].itertuples(index=False):
        flags.append({"ticker": row.ticker, "normalized_metric": row.normalized_metric, "severity": "ERROR", "flag": "DUPLICATE_COMPANY_PERIOD", "notes": "Duplicate normalized company-period observation."})
    available = pd.to_datetime(frame["available_at"], errors="coerce", utc=True)
    future = available.dt.date.gt(as_of)
    for row in frame.loc[future.fillna(False)].itertuples(index=False):
        flags.append({"ticker": row.ticker, "normalized_metric": row.normalized_metric, "severity": "ERROR", "flag": "FUTURE_AVAILABILITY", "notes": "Observation availability is after the requested as-of."})
    unsafe = frame["backtest_allowed"].astype(bool) & ~frame["point_in_time_safe"].astype(bool)
    for row in frame.loc[unsafe].itertuples(index=False):
        flags.append({"ticker": row.ticker, "normalized_metric": row.normalized_metric, "severity": "ERROR", "flag": "UNSAFE_BACKTEST_PERMISSION", "notes": "Backtest permission requires point-in-time-safe availability."})
    return pd.DataFrame(flags, columns=columns)


def _latest_metric(group: pd.DataFrame, metric: str) -> pd.Series | None:
    selected = group.loc[group["normalized_metric"].eq(metric)].copy()
    if selected.empty:
        return None
    selected["_end"] = pd.to_datetime(selected["period_end"], errors="coerce")
    selected["_available"] = pd.to_datetime(selected["available_at"], errors="coerce", utc=True)
    return selected.sort_values(["_end", "_available"]).iloc[-1]


def _growth(group: pd.DataFrame, metric: str) -> float:
    selected = group.loc[group["normalized_metric"].eq(metric)].copy()
    if len(selected) < 2:
        return np.nan
    selected["_end"] = pd.to_datetime(selected["period_end"], errors="coerce")
    selected = selected.sort_values("_end")
    latest = selected.iloc[-1]
    candidates = selected.loc[
        selected["fiscal_period"].eq(latest["fiscal_period"])
        & pd.to_numeric(selected["fiscal_year"], errors="coerce").eq(pd.to_numeric(latest["fiscal_year"], errors="coerce") - 1)
    ]
    if candidates.empty:
        return np.nan
    prior = float(candidates.iloc[-1]["raw_value"])
    return float(latest["raw_value"] / abs(prior) - 1.0) if prior != 0 else np.nan


def build_current_fundamental_snapshot(
    fundamentals: pd.DataFrame,
    universe: pd.DataFrame,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for member in universe.itertuples(index=False):
        company = fundamentals.loc[fundamentals["ticker"].eq(member.ticker)].copy() if not fundamentals.empty else pd.DataFrame(columns=FUNDAMENTAL_COLUMNS)
        values: dict[str, float] = {}
        latest_rows: dict[str, pd.Series | None] = {}
        for metric in ("revenue", "basic_eps", "diluted_eps", "operating_income", "net_income", "operating_cash_flow", "capital_expenditures", "free_cash_flow", "shares_outstanding"):
            latest_rows[metric] = _latest_metric(company, metric)
            values[metric] = float(latest_rows[metric]["raw_value"]) if latest_rows[metric] is not None else np.nan
        revenue = values["revenue"]
        operating_margin = values["operating_income"] / revenue if pd.notna(revenue) and revenue != 0 and pd.notna(values["operating_income"]) else np.nan
        net_margin = values["net_income"] / revenue if pd.notna(revenue) and revenue != 0 and pd.notna(values["net_income"]) else np.nan
        report_rows = [row for row in latest_rows.values() if row is not None]
        latest_report = max((pd.Timestamp(row["period_end"]) for row in report_rows), default=pd.NaT)
        latest_filing = max((pd.Timestamp(row["filing_date"]) for row in report_rows), default=pd.NaT)
        rows.append(
            {
                "ticker": member.ticker,
                "company": getattr(member, "company_name", ""),
                "latest_revenue": revenue,
                "revenue_yoy": _growth(company, "revenue"),
                "latest_eps": values["diluted_eps"] if pd.notna(values["diluted_eps"]) else values["basic_eps"],
                "eps_yoy": _growth(company, "diluted_eps") if pd.notna(values["diluted_eps"]) else _growth(company, "basic_eps"),
                "operating_margin": operating_margin,
                "operating_margin_change": np.nan,
                "net_margin": net_margin,
                "operating_cash_flow": values["operating_cash_flow"],
                "capex": values["capital_expenditures"],
                "free_cash_flow": values["free_cash_flow"],
                "fcf_yoy": _growth(company, "free_cash_flow"),
                "shares_outstanding": values["shares_outstanding"],
                "shares_outstanding_yoy": _growth(company, "shares_outstanding"),
                "latest_report_period": latest_report,
                "latest_filing_date": latest_filing,
                "forward_eps": np.nan,
                "forward_revenue": np.nan,
                "recent_eps_surprise": np.nan,
                "recent_eps_revision": np.nan,
                "coverage_status": "SEC_AVAILABLE" if not company.empty else "UNAVAILABLE",
                "source": "SEC EDGAR companyfacts" if not company.empty else "",
                "point_in_time_status": "PIT_SAFE" if not company.empty and company["point_in_time_safe"].all() else "UNAVAILABLE",
            }
        )
    return pd.DataFrame(rows, columns=CURRENT_SNAPSHOT_COLUMNS)


def augment_snapshot_with_alpha(
    snapshot: pd.DataFrame,
    *,
    reported_earnings: pd.DataFrame,
    current_estimates: pd.DataFrame,
) -> pd.DataFrame:
    """Add only explicitly classified Alpha fields to a current company snapshot."""

    result = snapshot.copy()
    for index, row in result.iterrows():
        symbol = row["ticker"]
        reported = reported_earnings.loc[reported_earnings["symbol"].eq(symbol)].copy() if not reported_earnings.empty else pd.DataFrame()
        estimates = current_estimates.loc[current_estimates["symbol"].eq(symbol)].copy() if not current_estimates.empty else pd.DataFrame()
        sources = [value for value in str(row.get("source", "")).split("; ") if value]
        statuses = [str(row.get("point_in_time_status", ""))]
        if not reported.empty:
            reported["_date"] = pd.to_datetime(reported["report_date"], errors="coerce")
            latest = reported.sort_values("_date").iloc[-1]
            result.at[index, "recent_eps_surprise"] = latest["raw_surprise"]
            sources.append("Alpha Vantage EARNINGS")
            statuses.append("PIT_SAFE")
        if not estimates.empty:
            estimates["_period"] = pd.to_datetime(estimates["fiscal_period"], errors="coerce")
            quarterly = estimates.loc[estimates["horizon"].eq("QUARTERLY")]
            latest = (quarterly if not quarterly.empty else estimates).sort_values("_period").iloc[0]
            result.at[index, "forward_eps"] = latest["forward_eps"]
            result.at[index, "forward_revenue"] = latest["forward_revenue"]
            sources.append("Alpha Vantage EARNINGS_ESTIMATES")
            statuses.append("CURRENT_ONLY")
        result.at[index, "source"] = "; ".join(dict.fromkeys(sources))
        if "CURRENT_ONLY" in statuses:
            result.at[index, "point_in_time_status"] = "MIXED_PIT_AND_CURRENT_ONLY"
    return result[CURRENT_SNAPSHOT_COLUMNS]


def feature_audit(
    candidates: Iterable[str],
    *,
    fundamentals: pd.DataFrame,
    universe_count: int,
    alpha_available: bool,
    reported_earnings: pd.DataFrame | None = None,
    current_estimates: pd.DataFrame | None = None,
) -> pd.DataFrame:
    sec_map = {
        "revenue_yoy": "revenue", "eps_yoy": "diluted_eps",
        "operating_income_yoy": "operating_income", "operating_margin": "operating_income",
        "operating_margin_change": "operating_income", "net_margin": "net_income",
        "free_cash_flow": "free_cash_flow", "free_cash_flow_yoy": "free_cash_flow",
        "shares_outstanding_growth": "shares_outstanding",
    }
    alpha_features = {"eps_surprise", "revenue_surprise", "forward_eps", "forward_revenue", "eps_revision_1m", "eps_revision_3m", "revenue_revision"}
    current_only = {"trailing_pe", "forward_pe", "earnings_yield", "earnings_yield_minus_real_yield"}
    rows: list[dict[str, Any]] = []
    for feature in candidates:
        source = "SEC EDGAR" if feature in sec_map else "Alpha Vantage" if feature in alpha_features else "Market/estimate provider"
        metric = sec_map.get(feature)
        covered = fundamentals.loc[fundamentals["normalized_metric"].eq(metric), "ticker"].nunique() if metric and not fundamentals.empty else 0
        coverage = 100.0 * covered / universe_count if universe_count else 0.0
        if feature in sec_map and covered:
            pit, status, historical = "PIT_SAFE", "USABLE_PIT" if coverage >= 80 else "PARTIAL_COVERAGE", True
        elif feature == "eps_surprise" and reported_earnings is not None and not reported_earnings.empty:
            covered = reported_earnings["symbol"].nunique()
            coverage = 100.0 * covered / universe_count if universe_count else 0.0
            pit, status, historical = "PIT_SAFE", "USABLE_PIT" if coverage >= 80 else "PARTIAL_COVERAGE", True
        elif feature in {"forward_eps", "forward_revenue"} and current_estimates is not None and not current_estimates.empty:
            covered = current_estimates["symbol"].nunique()
            coverage = 100.0 * covered / universe_count if universe_count else 0.0
            pit, status, historical = "CURRENT_ONLY", "CURRENT_ONLY", False
        elif feature in alpha_features:
            pit, status, historical = ("UNCLEAR_PIT", "UNCLEAR_PIT", False) if alpha_available else ("UNAVAILABLE", "UNAVAILABLE", False)
        elif feature in current_only:
            pit, status, historical = "CURRENT_ONLY", "UNAVAILABLE", False
        else:
            pit, status, historical = "UNAVAILABLE", "UNAVAILABLE", False
        rows.append(
            {
                "feature": feature, "source": source, "frequency": "company_reporting_or_daily",
                "coverage_start": "", "coverage_end": "", "company_coverage_pct": coverage,
                "point_in_time_status": pit,
                "historical_index_aggregation_allowed": False,
                "current_dashboard_allowed": status not in {"UNAVAILABLE", "UNCLEAR_PIT"},
                "historical_research_allowed": historical,
                "status": status,
                "notes": "Historical index aggregation remains blocked without point-in-time NDX membership and weights.",
            }
        )
    return pd.DataFrame(rows)
