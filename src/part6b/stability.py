"""Deterministic fold, coefficient, subsample, and regime stability summaries."""
from __future__ import annotations

import numpy as np
import pandas as pd


def coefficient_stability(coefficients: pd.DataFrame) -> pd.DataFrame:
    if coefficients.empty:
        return pd.DataFrame(columns=["asset", "target", "task", "model_family", "variant", "feature_id", "coefficient_name", "fold_count", "positive_sign_share", "negative_sign_share", "dominant_sign_share", "nonzero_share", "median_coefficient", "iqr_coefficient"])
    keys = ["asset", "target", "task", "model_family", "variant", "feature_id", "coefficient_name"]
    rows = []
    for key, group in coefficients.groupby(keys, sort=True, dropna=False):
        values = group["coefficient"].astype(float)
        pos, neg = float((values > 0).mean()), float((values < 0).mean())
        rows.append(dict(zip(keys, key), fold_count=len(group), positive_sign_share=pos, negative_sign_share=neg, dominant_sign_share=max(pos, neg), nonzero_share=float(group["nonzero"].astype(bool).mean()), median_coefficient=float(values.median()), iqr_coefficient=float(values.quantile(.75) - values.quantile(.25))))
    return pd.DataFrame(rows)


def fold_stability(folds: pd.DataFrame) -> pd.DataFrame:
    if folds.empty:
        return pd.DataFrame()
    keys = ["asset", "target", "task", "unit_type", "unit_id"]
    rows = []
    for key, group in folds.groupby(keys, sort=True):
        values = group["loss_improvement"].astype(float); positive = int((values > 0).sum())
        share = positive / len(values)
        rows.append(dict(zip(keys, key), eligible_fold_count=len(values), positive_improvement_fold_count=positive, negative_improvement_fold_count=int((values < 0).sum()), positive_fold_share=share, median_fold_improvement=float(values.median()), worst_fold_improvement=float(values.min()), best_fold_improvement=float(values.max()), instability_flag=bool(share < .40 or positive <= max(1, len(values) // 4))))
    return pd.DataFrame(rows)


def subsample_stability(detail: pd.DataFrame, boundaries: dict) -> pd.DataFrame:
    rows = []
    keys = ["asset", "target", "task", "unit_type", "unit_id"]
    if detail.empty: return pd.DataFrame()
    dates = pd.to_datetime(detail["observation_time"], utc=True)
    for key, group in detail.assign(_date=dates).groupby(keys, sort=True):
        for label, (start, end) in boundaries.items():
            sample = group[group["_date"].between(pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC"))]
            value = float(sample["loss_improvement"].mean()) if len(sample) else np.nan
            rows.append(dict(zip(keys, key), subsample=label, n=len(sample), loss_improvement=value, direction="POSITIVE" if value > 0 else "NON_POSITIVE" if np.isfinite(value) else "", status="AVAILABLE" if len(sample) else "INSUFFICIENT_SAMPLE"))
    return pd.DataFrame(rows)


def regime_stability(detail: pd.DataFrame, matrices: dict[str, pd.DataFrame], minimum_sample: int) -> pd.DataFrame:
    rows = []
    keys = ["asset", "target", "task", "unit_type", "unit_id"]
    if detail.empty: return pd.DataFrame()
    regimes = ["Reflation_Recovery", "Overheating_Late_Expansion", "High_Inflation_Slowdown", "Disinflationary_Slowdown"]
    augmented = []
    for asset, group in detail.groupby("asset", sort=True):
        matrix = matrices[asset]
        if "regime" not in matrix:
            temp = group.copy(); temp["regime"] = pd.NA
        else:
            lookup = dict(zip(pd.to_datetime(matrix["observation_time"], utc=True).astype(str), matrix["regime"]))
            temp = group.copy(); temp["regime"] = pd.to_datetime(temp["observation_time"], utc=True).astype(str).map(lookup)
        augmented.append(temp)
    data = pd.concat(augmented, ignore_index=True)
    for key, group in data.groupby(keys, sort=True):
        for regime in regimes:
            sample = group[group["regime"].eq(regime)]; n = len(sample)
            value = float(sample["loss_improvement"].mean()) if n else np.nan
            rows.append(dict(zip(keys, key), regime=regime, n_observations=n, loss_improvement=value, direction="POSITIVE" if value > 0 else "NON_POSITIVE" if np.isfinite(value) else "", status="AVAILABLE" if n >= minimum_sample else "INSUFFICIENT_SAMPLE"))
    return pd.DataFrame(rows)


def summarize_missingness(imputed: pd.DataFrame, complete: pd.DataFrame) -> pd.DataFrame:
    keys = ["asset", "target", "task", "model_family", "variant"]
    rows = []
    for key, group in imputed.groupby(keys, sort=True):
        other = complete
        for col, value in zip(keys, key): other = other[other[col].eq(value)]
        imp = group["loss"].mean() if "loss" in group else np.nan
        comp = other["loss"].mean() if len(other) and "loss" in other else np.nan
        rows.append(dict(zip(keys, key), imputed_loss=imp, complete_case_loss=comp, conclusion_changed=bool(np.isfinite(imp) and np.isfinite(comp) and np.sign(imp) != np.sign(comp)), status="AVAILABLE" if np.isfinite(comp) else "INSUFFICIENT_SAMPLE"))
    return pd.DataFrame(rows)
