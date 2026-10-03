"""Overlap-aware incremental-loss inference."""
from __future__ import annotations

from math import erf, sqrt
import numpy as np
import pandas as pd

HAC_LAGS = {"5D": 4, "10D": 9, "20D": 19}
MONTH_END_TARGETS = {"ME0", "ME1", "ME2", "ME3"}


def normal_two_sided_p(z: float) -> float:
    return float(2 * (1 - 0.5 * (1 + erf(abs(z) / sqrt(2)))))


def newey_west_mean_test(values, lag: int) -> tuple[float, float, int]:
    x = np.asarray(values, dtype=float); x = x[np.isfinite(x)]; n = len(x)
    if n < 3:
        return float(np.mean(x)) if n else float("nan"), float("nan"), n
    centered = x - x.mean(); long_run = float(centered @ centered / n)
    for k in range(1, min(lag, n - 1) + 1):
        gamma = float(centered[k:] @ centered[:-k] / n)
        long_run += 2 * (1 - k / (lag + 1)) * gamma
    se = sqrt(max(long_run, 0.0) / n)
    p = normal_two_sided_p(float(x.mean() / se)) if se > 0 else (0.0 if x.mean() != 0 else 1.0)
    return float(x.mean()), p, n


def incremental_inference(frame: pd.DataFrame, target: str, differential_column: str = "loss_improvement") -> dict:
    work = frame[["target_session", differential_column]].dropna().copy()
    if target in MONTH_END_TARGETS:
        work["destination_month"] = pd.to_datetime(work["target_session"], utc=True).dt.to_period("M").astype(str)
        values = work.groupby("destination_month", sort=True)[differential_column].mean().to_numpy()
        lag, method = 0, "DESTINATION_MONTH_AGGREGATED"
    else:
        values = work[differential_column].to_numpy(); lag, method = HAC_LAGS[target], f"NEWEY_WEST_HAC_LAG_{HAC_LAGS[target]}"
    mean, p, effective_n = newey_west_mean_test(values, lag)
    return {"absolute_loss_improvement": mean, "raw_p": p, "effective_n": effective_n, "inference_method": method, "hac_lag": lag}
