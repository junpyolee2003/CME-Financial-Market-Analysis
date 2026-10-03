"""Configurable portfolio caps and descriptive concentration context."""
from __future__ import annotations

import pandas as pd


def correlation_context(cross_asset: pd.DataFrame, left: str, right: str) -> dict:
    keys = {f"{left}_{right}", f"{right}_{left}"}
    rows = cross_asset[cross_asset.context.isin(keys) & cross_asset.analysis.eq("rolling_correlation_60D")]
    if rows.empty or rows.latest_pre2026_value.isna().all():
        return {"correlation_risk_status": "CONTEXT_UNAVAILABLE", "correlation": None, "source_context": None}
    row = rows.iloc[0]
    return {"correlation_risk_status": "FROZEN_DESCRIPTIVE_CONTEXT_AVAILABLE", "correlation": float(row.latest_pre2026_value), "source_context": row.context}


def portfolio_snapshot(asset_rows: list[dict], policy: dict, cross_asset: pd.DataFrame) -> dict:
    by_asset = {row["asset"]: row for row in asset_rows}
    clusters = {}
    for name, members in policy["clusters"].items():
        active = [asset for asset in members if by_asset[asset]["research_bias"] in {"LONG_BIAS", "SHORT_BIAS"}]
        directions = {by_asset[asset]["research_bias"] for asset in active}
        context = correlation_context(cross_asset, members[0], members[1]) if len(members) == 2 else {"correlation_risk_status": "SINGLE_ASSET_CLUSTER", "correlation": None, "source_context": None}
        same_direction = len(active) > 1 and len(directions) == 1
        correlated = same_direction and context["correlation"] is not None and abs(context["correlation"]) >= 0.5
        clusters[name] = {
            "assets": members, "active_research_bias_assets": active,
            "same_direction_exposure": same_direction, "same_direction_correlated_exposure": correlated,
            **context, "cluster_open_risk_cap_fraction": policy["cluster_open_risk_cap_fraction"],
        }
    return {
        "contract_status": "READY_GOVERNANCE_EXECUTION_INPUTS_PENDING",
        "policy_label": policy["policy_label"],
        "per_trade_risk_budget_fraction": policy["per_trade_risk_budget_fraction"],
        "portfolio_total_open_risk_cap_fraction": policy["portfolio_total_open_risk_cap_fraction"],
        "cluster_open_risk_cap_fraction": policy["cluster_open_risk_cap_fraction"],
        "normalized_research_risk_units": {asset: 1.0 if row["research_bias"] in {"LONG_BIAS", "SHORT_BIAS"} else 0.0 for asset, row in by_asset.items()},
        "executable_open_risk_fraction": None, "clusters": clusters,
        "limitations": ["Frozen cross-asset context is descriptive, not predictive or causal.", "Executable risk requires account equity, exact quotes, contract selection and open-position state."],
    }
