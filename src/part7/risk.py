"""Return-space risk geometry, freshness and executable sizing gates."""
from __future__ import annotations

from datetime import date
import math
import pandas as pd


def freshness(forecast_as_of: str | None, runtime_date: str, fresh_max: int = 2, aging_max: int = 5) -> dict:
    if not forecast_as_of:
        return {"freshness_status": "DATA_UNAVAILABLE", "calendar_age_days": None}
    age = (date.fromisoformat(runtime_date) - pd.Timestamp(forecast_as_of).date()).days
    status = "FRESH" if age <= fresh_max else "AGING" if age <= aging_max else "STALE"
    return {"freshness_status": status, "calendar_age_days": int(age)}


def return_risk_levels(signal: str, component: dict) -> dict:
    empty = {
        "return_space_stop": None, "base_target_return": None, "extended_target_return": None,
        "expected_upside_or_downside": None, "adverse_return_distance": None,
        "base_reward_distance": None, "extended_reward_distance": None,
        "base_reward_to_risk": None, "extended_reward_to_risk": None,
    }
    if signal not in {"LONG", "SHORT"} or not bool(component.get("predictive")):
        return {"risk_level_status": "NO_VALIDATED_ACTIVE_SIGNAL", **empty}
    quantiles = component.get("return_quantiles", {})
    expected = component.get("expected_return")
    if signal == "LONG":
        stop, base, extended = quantiles.get("p10_return"), quantiles.get("p75_return"), quantiles.get("p90_return")
        valid = stop is not None and base is not None and extended is not None and stop < 0 < base <= extended
        adverse = -stop if valid else None; base_reward = base if valid else None; extended_reward = extended if valid else None
        expected_move = expected if valid and expected is not None and expected > 0 else None
    else:
        stop, base, extended = quantiles.get("p90_return"), quantiles.get("p25_return"), quantiles.get("p10_return")
        valid = stop is not None and base is not None and extended is not None and extended <= base < 0 < stop
        adverse = stop if valid else None; base_reward = -base if valid else None; extended_reward = -extended if valid else None
        expected_move = -expected if valid and expected is not None and expected < 0 else None
    if not valid or expected_move is None:
        return {"risk_level_status": "INVALID_FORECAST_GEOMETRY", **empty}
    return {
        "risk_level_status": "VALID_RETURN_SPACE_LEVELS",
        "return_space_stop": float(stop), "base_target_return": float(base), "extended_target_return": float(extended),
        "expected_upside_or_downside": float(expected_move), "adverse_return_distance": float(adverse),
        "base_reward_distance": float(base_reward), "extended_reward_distance": float(extended_reward),
        "base_reward_to_risk": float(base_reward / adverse), "extended_reward_to_risk": float(extended_reward / adverse),
    }


def contract_quantity(account_equity, risk_budget_fraction, entry_price, stop_price, contract_point_value):
    inputs = [account_equity, risk_budget_fraction, entry_price, stop_price, contract_point_value]
    if any(value is None for value in inputs):
        return None
    dollar_risk = abs(float(entry_price) - float(stop_price)) * float(contract_point_value)
    if dollar_risk <= 0 or float(account_equity) <= 0 or float(risk_budget_fraction) <= 0:
        return None
    return int(math.floor(float(account_equity) * float(risk_budget_fraction) / dollar_risk))


def execution_decision(*, research_bias: str, freshness_status: str, reference_price_status: str, contract_ready: bool, account_equity, event_blocked: bool) -> dict:
    blockers = []
    if freshness_status == "STALE": blockers.append("DATA_STALE")
    if reference_price_status == "REFERENCE_PRICE_PROVIDER_REQUIRED": blockers.append("REFERENCE_PRICE_PROVIDER_REQUIRED")
    if not contract_ready: blockers.append("CONTRACT_SPEC_REQUIRED")
    if account_equity is None: blockers.append("ACCOUNT_EQUITY_REQUIRED")
    if event_blocked: blockers.append("EVENT_RISK_BLOCKED")
    if not blockers:
        status = "EXECUTION_READY"
    elif len(blockers) == 1:
        status = blockers[0]
    else:
        status = "MULTIPLE_BLOCKERS"
    action = None
    if not blockers:
        action = "LONG" if research_bias == "LONG_BIAS" else "SHORT" if research_bias == "SHORT_BIAS" else "NO_TRADE"
    return {"execution_status": status, "trade_action": action, "blocker_reasons": blockers}
