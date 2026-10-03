"""Empirical return-distribution and historical market-state helpers."""
from __future__ import annotations

import numpy as np
import pandas as pd


RETURN_QUANTILES = (0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95)


def forecast_distribution(point_estimate: float, residuals: np.ndarray) -> dict:
    """Shift frozen pre-2026 OOS residuals by a final point forecast."""
    samples = float(point_estimate) + np.asarray(residuals, dtype=float)
    if not len(samples) or not np.isfinite(samples).all():
        raise ValueError("forecast distribution requires finite OOS residuals")
    values = np.quantile(samples, RETURN_QUANTILES)
    quantiles = {f"p{int(q * 100):02d}_return": float(value) for q, value in zip(RETURN_QUANTILES, values)}
    return {
        "point_estimate": float(point_estimate),
        "expected_return": float(np.mean(samples)),
        "median_return": float(np.median(samples)),
        **quantiles,
        "probability_return_gt_0": float(np.mean(samples > 0)),
        "distribution_sample_size": int(len(samples)),
    }


def historical_terciles(outcomes: pd.Series, observation_time: pd.Series) -> tuple[float, float]:
    """Freeze thresholds from finite target outcomes strictly before 2026."""
    time = pd.to_datetime(observation_time, utc=True)
    if time.ge(pd.Timestamp("2026-01-01", tz="UTC")).any():
        raise ValueError("2026 row supplied to historical market-state thresholds")
    values = pd.to_numeric(outcomes, errors="coerce").dropna().to_numpy(float)
    if not len(values):
        raise ValueError("no historical outcomes for market-state thresholds")
    lower, upper = np.quantile(values, [1 / 3, 2 / 3])
    return float(lower), float(upper)


def market_state_probabilities(point_estimate: float, residuals: np.ndarray, lower: float, upper: float) -> dict:
    samples = float(point_estimate) + np.asarray(residuals, dtype=float)
    bear = float(np.mean(samples < lower))
    bull = float(np.mean(samples > upper))
    base = float(1.0 - bear - bull)
    return {
        "state_probability_label": "HISTORICAL_RETURN_TERCILE_STATE_PROBABILITIES",
        "historical_bear_threshold": float(lower),
        "historical_bull_threshold": float(upper),
        "bear_probability": bear,
        "base_probability": base,
        "bull_probability": bull,
    }


def target_period(forecast_as_of: str | None, target: str) -> str | None:
    if forecast_as_of is None or not target.startswith("ME"):
        return None
    period = pd.Timestamp(forecast_as_of).tz_localize(None).to_period("M") + int(target[-1])
    return str(period)
