"""Transition-risk diagnostics for the frozen macro-regime engines."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Iterable, Mapping


DEFAULT_KMEANS_WEAK_THRESHOLD = 0.10
DEFAULT_ECONOMIC_WEAK_THRESHOLD = 0.02


@dataclass(frozen=True)
class TransitionReading:
    engine_agreement: bool
    kmeans_weak_margin: bool
    economic_weak_margin: bool
    transition_risk: str
    transition_drivers: str


def _finite_float(value: Any, name: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number, got {value!r}.") from exc
    if not math.isfinite(result):
        raise ValueError(f"{name} must be a finite number, got {value!r}.")
    return result


def assess_transition_point(
    kmeans_regime: str,
    economic_regime: str,
    kmeans_confidence: float,
    economic_confidence: float,
    *,
    kmeans_weak_threshold: float = DEFAULT_KMEANS_WEAK_THRESHOLD,
    economic_weak_threshold: float = DEFAULT_ECONOMIC_WEAK_THRESHOLD,
) -> TransitionReading:
    """Assess transition risk without treating margins as probabilities."""

    if not kmeans_regime or not economic_regime:
        raise ValueError("Both regime labels are required.")
    kmeans_margin = _finite_float(kmeans_confidence, "kmeans_confidence")
    economic_margin = _finite_float(economic_confidence, "economic_confidence")
    kmeans_threshold = _finite_float(
        kmeans_weak_threshold, "kmeans_weak_threshold"
    )
    economic_threshold = _finite_float(
        economic_weak_threshold, "economic_weak_threshold"
    )
    if kmeans_threshold < 0 or economic_threshold < 0:
        raise ValueError("Weak-margin thresholds must be non-negative.")

    agreement = kmeans_regime == economic_regime
    kmeans_weak = kmeans_margin < kmeans_threshold
    economic_weak = economic_margin < economic_threshold

    drivers: list[str] = []
    if not agreement:
        drivers.append("engine_disagreement")
    if kmeans_weak:
        drivers.append("weak_kmeans_margin")
    if economic_weak:
        drivers.append("weak_economic_margin")

    if not agreement:
        risk = "High"
    elif kmeans_weak or economic_weak:
        risk = "Elevated"
    else:
        risk = "Low"

    return TransitionReading(
        engine_agreement=agreement,
        kmeans_weak_margin=kmeans_weak,
        economic_weak_margin=economic_weak,
        transition_risk=risk,
        transition_drivers=";".join(drivers) if drivers else "none",
    )


def assess_transition_records(
    records: Iterable[Mapping[str, Any]],
    *,
    kmeans_regime_col: str = "KMeans_Macro_Regime",
    economic_regime_col: str = "Economic_Engine_Regime",
    kmeans_confidence_col: str = "KMeans_Confidence",
    economic_confidence_col: str = "Economic_Confidence",
    kmeans_weak_threshold: float = DEFAULT_KMEANS_WEAK_THRESHOLD,
    economic_weak_threshold: float = DEFAULT_ECONOMIC_WEAK_THRESHOLD,
) -> list[dict[str, Any]]:
    required = (
        kmeans_regime_col,
        economic_regime_col,
        kmeans_confidence_col,
        economic_confidence_col,
    )
    output: list[dict[str, Any]] = []
    for record in records:
        missing = [name for name in required if name not in record]
        if missing:
            raise KeyError(f"Missing transition columns: {missing}")
        reading = assess_transition_point(
            str(record[kmeans_regime_col]),
            str(record[economic_regime_col]),
            record[kmeans_confidence_col],
            record[economic_confidence_col],
            kmeans_weak_threshold=kmeans_weak_threshold,
            economic_weak_threshold=economic_weak_threshold,
        )
        row = dict(record)
        row.update(
            {
                "Engine_Agreement": reading.engine_agreement,
                "KMeans_Weak_Margin": reading.kmeans_weak_margin,
                "Economic_Weak_Margin": reading.economic_weak_margin,
                "Transition_Risk": reading.transition_risk,
                "Transition_Drivers": reading.transition_drivers,
            }
        )
        output.append(row)
    return output
