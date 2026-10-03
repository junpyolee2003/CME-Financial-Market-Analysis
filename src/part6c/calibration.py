"""OOS-only residual and probability calibration for frozen components."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression


def _split(frame: pd.DataFrame, share: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    ordered = frame.sort_values(["observation_time", "fold_id"], kind="mergesort").reset_index(drop=True)
    cutoff = int(np.floor(len(ordered) * share))
    return ordered.iloc[:cutoff].copy(), ordered.iloc[cutoff:].copy()


def _log_loss(actual, probability) -> float:
    p = np.clip(np.asarray(probability, dtype=float), 1e-12, 1 - 1e-12)
    y = np.asarray(actual, dtype=int)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def _logit(probability):
    p = np.clip(np.asarray(probability, dtype=float), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p)).reshape(-1, 1)


def continuous_residual_calibration(frame: pd.DataFrame, config: dict) -> tuple[dict, np.ndarray]:
    if pd.to_datetime(frame.observation_time, utc=True).ge(pd.Timestamp("2026-01-01", tz="UTC")).any():
        raise ValueError("2026 row in residual calibration")
    calibration, evaluation = _split(frame, config["chronological_train_share"])
    calibration_residual = (calibration.actual - calibration.prediction).to_numpy(float)
    all_residual = (frame.actual - frame.prediction).to_numpy(float)
    enough = len(calibration) >= config["minimum_calibration_rows"] and len(evaluation) >= config["minimum_evaluation_rows"]
    diagnostics = {}
    for level in config["central_interval_levels"]:
        lower_q, upper_q = (1 - level) / 2, 1 - (1 - level) / 2
        lower, upper = np.quantile(calibration_residual, [lower_q, upper_q])
        covered = (evaluation.actual >= evaluation.prediction + lower) & (evaluation.actual <= evaluation.prediction + upper)
        diagnostics[f"coverage_{int(level * 100)}"] = float(covered.mean()) if len(evaluation) else np.nan
    quantiles = {f"q{int(q*100):02d}": float(np.quantile(all_residual, q)) for q in config["residual_quantiles"]}
    summary = {
        "calibration_method": "EMPIRICAL_OOS_RESIDUAL_DISTRIBUTION",
        "calibration_status": "CALIBRATED" if enough else "CALIBRATION_SAMPLE_INSUFFICIENT",
        "diagnostic_label": "POST_SELECTION_CALIBRATION_DIAGNOSTIC",
        "calibration_rows": len(calibration), "evaluation_rows": len(evaluation), "deployment_rows": len(frame),
        "mean_residual": float(np.mean(all_residual)), "median_residual": float(np.median(all_residual)),
        "residual_std": float(np.std(all_residual, ddof=1)), **quantiles, **diagnostics,
    }
    return summary, all_residual


def _fit_calibrator(method: str, probability, actual):
    if method == "IDENTITY": return None
    if method == "PLATT":
        return LogisticRegression(solver="lbfgs", random_state=42).fit(_logit(probability), np.asarray(actual, dtype=int))
    if method == "ISOTONIC":
        return IsotonicRegression(out_of_bounds="clip").fit(np.asarray(probability, dtype=float), np.asarray(actual, dtype=int))
    raise ValueError(method)


def apply_calibrator(method: str, calibrator, probability) -> np.ndarray:
    raw = np.asarray(probability, dtype=float)
    if method == "IDENTITY": return np.clip(raw, 0, 1)
    if method == "PLATT": return calibrator.predict_proba(_logit(raw))[:, 1]
    if method == "ISOTONIC": return np.asarray(calibrator.predict(raw), dtype=float)
    raise ValueError(method)


def direction_calibration(frame: pd.DataFrame, component_type: str, config: dict) -> tuple[dict, object | None]:
    if pd.to_datetime(frame.observation_time, utc=True).ge(pd.Timestamp("2026-01-01", tz="UTC")).any():
        raise ValueError("2026 row in probability calibration")
    calibration, evaluation = _split(frame, config["chronological_train_share"])
    enough = len(calibration) >= config["minimum_calibration_rows"] and len(evaluation) >= config["minimum_evaluation_rows"]
    methods = ["IDENTITY"] if component_type == "BENCHMARK_FALLBACK" or not enough else config["direction_methods"]
    candidates = []
    for rank, method in enumerate(methods):
        fitted = _fit_calibrator(method, calibration.prediction, calibration.actual)
        evaluated = apply_calibrator(method, fitted, evaluation.prediction)
        brier = float(np.mean((evaluation.actual.to_numpy(int) - evaluated) ** 2)) if len(evaluation) else np.nan
        candidates.append((brier, rank, method, _log_loss(evaluation.actual, evaluated) if len(evaluation) else np.nan))
    _, _, selected, evaluation_log_loss = min(candidates, key=lambda row: (row[0] if np.isfinite(row[0]) else np.inf, row[1]))
    deployed = _fit_calibrator(selected, frame.prediction, frame.actual)
    evaluated_brier = next(row[0] for row in candidates if row[2] == selected)
    return {
        "calibration_method": selected,
        "calibration_status": "BENCHMARK_IDENTITY" if component_type == "BENCHMARK_FALLBACK" else "CALIBRATED" if enough else "CALIBRATION_SAMPLE_INSUFFICIENT",
        "diagnostic_label": "POST_SELECTION_CALIBRATION_DIAGNOSTIC",
        "calibration_rows": len(calibration), "evaluation_rows": len(evaluation), "deployment_rows": len(frame),
        "evaluation_brier": evaluated_brier, "evaluation_log_loss": evaluation_log_loss,
        "candidate_evaluation_brier": {method: brier for brier, _, method, _ in candidates},
    }, deployed
