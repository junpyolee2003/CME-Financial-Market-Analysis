"""Fixed, non-optimized signal and multi-horizon bias rules."""
from __future__ import annotations


ACTIVE_ROLES = {"TACTICAL", "SWING"}


def horizon_signal(component: dict, role: str, long_threshold: float = 0.60, short_threshold: float = 0.40) -> dict:
    predictive = bool(component.get("predictive"))
    probability = component.get("direction_probability")
    expected = component.get("expected_return")
    eligible = predictive and role in ACTIVE_ROLES and probability is not None and expected is not None
    signal = "FLAT"
    if eligible and float(probability) >= long_threshold and float(expected) > 0:
        signal = "LONG"
    elif eligible and float(probability) <= short_threshold and float(expected) < 0:
        signal = "SHORT"
    return {
        "strategy_signal": signal,
        "active_signal_eligible": eligible,
        "policy_label": "FIXED_STRATEGY_POLICY_THRESHOLD_NOT_MODEL_OPTIMIZED",
        "model_component_type": component.get("component_type"),
    }


def tactical_bias(signals: dict[str, str], predictive: dict[str, bool]) -> str:
    eligible = [signals[target] for target in ("5D", "10D") if predictive.get(target, False)]
    if not eligible:
        return "INSUFFICIENT_PREDICTIVE_EVIDENCE"
    active = {signal for signal in eligible if signal != "FLAT"}
    if active == {"LONG", "SHORT"}:
        return "MIXED"
    if active == {"LONG"}:
        return "LONG_BIAS"
    if active == {"SHORT"}:
        return "SHORT_BIAS"
    return "NEUTRAL"


def swing_confirmation(signals: dict[str, str], predictive: dict[str, bool]) -> str:
    eligible = [signals[target] for target in ("ME0", "ME1") if predictive.get(target, False)]
    if not eligible:
        return "NO_VALIDATED_SWING_MODEL"
    active = {signal for signal in eligible if signal != "FLAT"}
    if active == {"LONG", "SHORT"}:
        return "MIXED"
    if active == {"LONG"}:
        return "CONFIRMS_LONG"
    if active == {"SHORT"}:
        return "CONFIRMS_SHORT"
    return "NEUTRAL"


def research_bias_from_tactical(bias: str) -> str:
    return bias if bias in {"LONG_BIAS", "SHORT_BIAS", "NEUTRAL", "MIXED", "INSUFFICIENT_PREDICTIVE_EVIDENCE"} else "INSUFFICIENT_PREDICTIVE_EVIDENCE"
