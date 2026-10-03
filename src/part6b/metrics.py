"""Part 6B continuous and direction metrics."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import balanced_accuracy_score, roc_auc_score


def continuous_metrics(actual, prediction, benchmark=None) -> dict:
    y = np.asarray(actual, dtype=float); p = np.asarray(prediction, dtype=float)
    valid = np.isfinite(y) & np.isfinite(p); y, p = y[valid], p[valid]
    if not len(y):
        return {key: None for key in ["MAE", "RMSE", "OOS_R2", "directional_accuracy", "spearman", "prediction_mean", "prediction_std", "n_oos"]}
    result = {
        "MAE": float(np.mean(np.abs(y - p))), "RMSE": float(np.sqrt(np.mean((y - p) ** 2))),
        "directional_accuracy": float(np.mean((y >= 0) == (p >= 0))),
        "spearman": float(pd.Series(y).corr(pd.Series(p), method="spearman")) if len(y) > 1 else None,
        "prediction_mean": float(np.mean(p)), "prediction_std": float(np.std(p, ddof=0)), "n_oos": int(len(y)),
    }
    if benchmark is not None:
        b = np.asarray(benchmark, dtype=float)[valid]
        denom = np.sum((y - b) ** 2)
        result["OOS_R2"] = float(1 - np.sum((y - p) ** 2) / denom) if denom > 0 else None
    else:
        result["OOS_R2"] = None
    return result


def classification_metrics(actual, probability, benchmark=None) -> dict:
    y = np.asarray(actual, dtype=int); p = np.clip(np.asarray(probability, dtype=float), 1e-12, 1 - 1e-12)
    label = p >= 0.5
    result = {
        "Brier": float(np.mean((y - p) ** 2)),
        "log_loss": float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))),
        "accuracy": float(np.mean(label == y)),
        "balanced_accuracy": float(balanced_accuracy_score(y, label)) if len(np.unique(y)) == 2 else None,
        "ROC_AUC": float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else None,
        "n_oos": int(len(y)),
    }
    result["base_rate_comparison"] = float(np.mean((y - np.asarray(benchmark)) ** 2) - result["Brier"]) if benchmark is not None else None
    return result
