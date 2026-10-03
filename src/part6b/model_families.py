"""Small deterministic model family and nested time-series tuning helpers."""
from __future__ import annotations

from dataclasses import dataclass
import itertools
import warnings
import numpy as np
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import ElasticNet, LinearRegression, LogisticRegression, Ridge


@dataclass(frozen=True)
class FitSpec:
    model_id: str
    params: dict[str, float]
    tuning_status: str


def inner_splits(n: int, *, minimum_train: int = 252, minimum_validation: int = 60, maximum_splits: int = 3) -> list[tuple[np.ndarray, np.ndarray]]:
    if n < minimum_train + minimum_validation:
        return []
    validation = max(minimum_validation, min(252, n // (maximum_splits + 2)))
    starts = list(range(max(minimum_train, n - maximum_splits * validation), n, validation))
    splits = []
    for start in starts[-maximum_splits:]:
        stop = min(start + validation, n)
        if stop > start and start >= minimum_train:
            splits.append((np.arange(start), np.arange(start, stop)))
    return splits


def _continuous_model(model_id: str, params: dict[str, float]):
    if model_id == "OLS":
        return LinearRegression()
    if model_id == "RIDGE":
        return Ridge(alpha=float(params.get("alpha", 1.0)))
    if model_id == "ELASTIC_NET":
        return ElasticNet(alpha=float(params.get("alpha", 0.01)), l1_ratio=float(params.get("l1_ratio", 0.5)), max_iter=5000, random_state=42)
    raise ValueError(model_id)


def tune_continuous(model_id: str, x: np.ndarray, y: np.ndarray, grid: dict, inner_policy: dict) -> FitSpec:
    if model_id == "OLS":
        return FitSpec(model_id, {}, "NO_TUNING")
    if model_id == "RIDGE":
        candidates = [{"alpha": value} for value in grid["ridge_alpha"]]
        default = {"alpha": grid["defaults"]["ridge_alpha"]}
    else:
        candidates = [{"alpha": a, "l1_ratio": r} for a, r in itertools.product(grid["elastic_alpha"], grid["elastic_l1_ratio"])]
        default = {"alpha": grid["defaults"]["elastic_alpha"], "l1_ratio": grid["defaults"]["elastic_l1_ratio"]}
    splits = inner_splits(len(y), minimum_train=inner_policy["minimum_training_rows"], minimum_validation=inner_policy["minimum_validation_rows"], maximum_splits=inner_policy["maximum_splits"])
    if not splits:
        return FitSpec(model_id, default, "FIXED_DEFAULT_INSUFFICIENT_INNER_SAMPLE")
    scores = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ConvergenceWarning)
        for params in candidates:
            losses = []
            for train, valid in splits:
                model = _continuous_model(model_id, params).fit(x[train], y[train])
                losses.append(float(np.mean((y[valid] - model.predict(x[valid])) ** 2)))
            scores.append((float(np.mean(losses)), tuple(sorted(params.items())), params))
    return FitSpec(model_id, min(scores, key=lambda item: (item[0], item[1]))[2], "NESTED_EXPANDING_CV")


def fit_continuous(spec: FitSpec, x: np.ndarray, y: np.ndarray):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ConvergenceWarning)
        return _continuous_model(spec.model_id, spec.params).fit(x, y)


def tune_logistic(x: np.ndarray, y: np.ndarray, grid: dict, inner_policy: dict) -> FitSpec:
    default = {"C": grid["defaults"]["logistic_c"]}
    splits = inner_splits(len(y), minimum_train=inner_policy["minimum_training_rows"], minimum_validation=inner_policy["minimum_validation_rows"], maximum_splits=inner_policy["maximum_splits"])
    if not splits or len(np.unique(y)) < 2:
        return FitSpec("LOGISTIC_L2", default, "FIXED_DEFAULT_INSUFFICIENT_INNER_SAMPLE")
    scores = []
    for c in grid["logistic_c"]:
        losses = []
        for train, valid in splits:
            if len(np.unique(y[train])) < 2:
                continue
            model = LogisticRegression(C=float(c), penalty="l2", solver="liblinear", random_state=42, max_iter=1000).fit(x[train], y[train])
            probability = np.clip(model.predict_proba(x[valid])[:, 1], 1e-12, 1 - 1e-12)
            losses.append(float(-np.mean(y[valid] * np.log(probability) + (1 - y[valid]) * np.log(1 - probability))))
        if losses:
            scores.append((float(np.mean(losses)), float(c)))
    if not scores:
        return FitSpec("LOGISTIC_L2", default, "FIXED_DEFAULT_INSUFFICIENT_INNER_SAMPLE")
    return FitSpec("LOGISTIC_L2", {"C": min(scores)[1]}, "NESTED_EXPANDING_CV")


def fit_logistic(spec: FitSpec, x: np.ndarray, y: np.ndarray):
    return LogisticRegression(C=float(spec.params["C"]), penalty="l2", solver="liblinear", random_state=42, max_iter=1000).fit(x, y)
