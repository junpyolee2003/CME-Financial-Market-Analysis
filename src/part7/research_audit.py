"""Lightweight strategy diagnostics from frozen Part 6B OOS predictions."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.part6c.calibration import apply_calibrator


def empirical_positive_probability(point_predictions, residuals) -> np.ndarray:
    sorted_residuals = np.sort(np.asarray(residuals, dtype=float))
    points = np.asarray(point_predictions, dtype=float)
    non_positive = np.searchsorted(sorted_residuals, -points, side="right")
    return 1.0 - non_positive / len(sorted_residuals)


def strategy_rows(
    continuous_oos: pd.DataFrame,
    direction_oos: pd.DataFrame | None,
    residuals: np.ndarray,
    direction_method: str | None,
    direction_calibrator,
    predictive_continuous: bool,
    active_role: bool,
    long_threshold: float,
    short_threshold: float,
) -> pd.DataFrame:
    frame = continuous_oos.copy()
    frame["observation_time"] = pd.to_datetime(frame.observation_time, utc=True)
    frame["target_session"] = pd.to_datetime(frame.target_session, utc=True)
    frame["expected_return"] = pd.to_numeric(frame.prediction, errors="coerce") + float(np.mean(residuals))
    if direction_oos is not None:
        probability = direction_oos[["observation_time", "fold_id", "prediction"]].copy()
        probability["observation_time"] = pd.to_datetime(probability.observation_time, utc=True)
        probability = probability.rename(columns={"prediction": "raw_direction_probability"})
        frame = frame.merge(probability, on=["observation_time", "fold_id"], how="inner", validate="one_to_one")
        frame["direction_probability"] = apply_calibrator(direction_method, direction_calibrator, frame.raw_direction_probability)
    else:
        frame["direction_probability"] = empirical_positive_probability(frame.prediction, residuals)
    eligible = bool(predictive_continuous and active_role)
    frame["strategy_signal"] = "FLAT"
    if eligible:
        frame.loc[frame.direction_probability.ge(long_threshold) & frame.expected_return.gt(0), "strategy_signal"] = "LONG"
        frame.loc[frame.direction_probability.le(short_threshold) & frame.expected_return.lt(0), "strategy_signal"] = "SHORT"
    frame["signed_strategy_return"] = np.where(
        frame.strategy_signal.eq("LONG"), frame.actual,
        np.where(frame.strategy_signal.eq("SHORT"), -frame.actual, np.nan),
    )
    return frame


def summarize(frame: pd.DataFrame, *, asset: str, target: str, diagnostic_label: str) -> dict:
    active = frame[frame.strategy_signal.isin(["LONG", "SHORT"])]
    longs = active[active.strategy_signal.eq("LONG")]
    shorts = active[active.strategy_signal.eq("SHORT")]
    signed = pd.to_numeric(active.signed_strategy_return, errors="coerce")
    return {
        "asset": asset, "target": target, "diagnostic_label": diagnostic_label,
        "signal_count": int(len(frame)), "long_count": int(frame.strategy_signal.eq("LONG").sum()),
        "short_count": int(frame.strategy_signal.eq("SHORT").sum()), "flat_count": int(frame.strategy_signal.eq("FLAT").sum()),
        "active_count": int(len(active)), "hit_rate_when_active": float(signed.gt(0).mean()) if len(active) else np.nan,
        "mean_actual_return_when_long": float(longs.actual.mean()) if len(longs) else np.nan,
        "mean_negative_actual_return_when_short": float((-shorts.actual).mean()) if len(shorts) else np.nan,
        "mean_signed_strategy_return": float(signed.mean()) if len(active) else np.nan,
        "median_signed_strategy_return": float(signed.median()) if len(active) else np.nan,
        "win_rate": float(signed.gt(0).mean()) if len(active) else np.nan,
        "worst_realized_forward_return": float(signed.min()) if len(active) else np.nan,
        "best_realized_forward_return": float(signed.max()) if len(active) else np.nan,
        "pnl_validity": "NOT_EXACT_FUTURES_PNL", "threshold_optimized": False, "2026_outcomes_used": False,
    }


def non_overlapping_rows(frame: pd.DataFrame) -> pd.DataFrame:
    """Greedily retain rows whose observation follows the last retained target session."""
    ordered = frame.sort_values(["observation_time", "fold_id"], kind="mergesort")
    keep, last_target = [], None
    for row in ordered.itertuples():
        if last_target is None or row.observation_time > last_target:
            keep.append(row.Index)
            last_target = row.target_session
    return ordered.loc[ordered.index.isin(keep)].copy()
