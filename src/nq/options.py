"""NQ futures-options reference adapter and multi-asset registry outputs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from src.market.options import (
    CQGOptionsProvider,
    CMEOptionsProvider,
    DERIVED_FEATURES,
    YahooFuturesOptionsProvider,
    derive_options_features,
    empty_chain,
    expiry_summary,
    multi_asset_options_registry,
    strike_concentration,
)


ROOT = Path(__file__).resolve().parents[2]


def options_feature_catalog() -> pd.DataFrame:
    definitions = {
        "put_call_volume_ratio": "Total put volume / total call volume",
        "put_call_oi_ratio": "Total put open interest / total call open interest",
        "atm_iv": "Mean IV at strike nearest underlying for nearest expiry",
        "atm_iv_change": "Change from prior archived snapshot ATM IV",
        "iv_term_slope": "Linear slope of expiry ATM IV over DTE",
        "skew_25d": "25-delta put IV minus 25-delta call IV",
        "skew_change": "Change from prior archived snapshot 25-delta skew",
        "implied_expected_move": "Underlying × ATM IV × sqrt(DTE/365); dispersion, not forecast mean",
        "call_oi_concentration_near_price": "Share at nearest major call OI strike",
        "put_oi_concentration_near_price": "Share at nearest major put OI strike",
        "nearest_major_call_oi_distance": "Relative distance to nearest major call OI strike",
        "nearest_major_put_oi_distance": "Relative distance to nearest major put OI strike",
        "expiry_oi_concentration": "Largest expiry share of total OI",
    }
    return pd.DataFrame([
        {"feature_id": feature, "definition": definitions[feature], "derivation_class": "DERIVED", "research_status": "CANDIDATE_UNVALIDATED", "directional_interpretation": False}
        for feature in DERIVED_FEATURES
    ])


def provider_status() -> dict[str, Any]:
    providers = [CQGOptionsProvider(), CMEOptionsProvider(), YahooFuturesOptionsProvider()]
    return {
        "overall_status": "NO_ENTITLED_PROVIDER_CONFIGURED",
        "production_chain_available": False,
        "providers": {provider.name: dict(provider.status()) for provider in providers},
        "substitution_policy": "QQQ/NDX options are not substitutes for NQ futures options.",
        "secrets_emitted": False,
    }


def options_history_availability() -> pd.DataFrame:
    return pd.DataFrame([
        {
            "asset": asset, "status": "LICENSE_REQUIRED", "pit_defensible_history_available": False,
            "limitation": "No licensed historical futures-options chain is configured; current ETF/index options are not substitutes.",
        }
        for asset in ("NQ", "GC", "SI", "CL", "NG")
    ])


def build_nq_options_state(config: Mapping[str, Any], *, refresh_current: bool = False) -> dict[str, Any]:
    del config
    status = provider_status()
    chain = empty_chain()
    # A refresh request cannot bypass missing CQG entitlement/CME licensing.
    attempted = bool(refresh_current)
    features = derive_options_features(chain)
    snapshot = pd.DataFrame([{
        "as_of": pd.Timestamp.now(tz="UTC").isoformat(), "asset": "NQ",
        "underlying_symbol": "NQ", "underlying_contract": None,
        "status": "ENTITLEMENT_REQUIRED", "provider": None,
        "collection_attempted": attempted, "chain_obtained": False,
        "expiries": None, "atm_iv": features["atm_iv"],
        "put_call_volume_ratio": features["put_call_volume_ratio"],
        "put_call_oi_ratio": features["put_call_oi_ratio"],
        "skew_25d": features["skew_25d"],
        "implied_expected_move": features["implied_expected_move"],
        "iv_available": False, "oi_available": False, "volume_available": False,
        "greeks_available": False, "directional_interpretation": False,
        "limitation": "CQG entitlement and licensed CME options access are not configured; Yahoo futures options are unsupported.",
    }])
    return {
        "chain": chain, "features": features, "snapshot": snapshot,
        "strike_concentration": strike_concentration(chain),
        "expiry_summary": expiry_summary(chain),
        "provider_status": status,
        "history": options_history_availability(),
        "registry": multi_asset_options_registry(),
    }
