"""Genuine expanding-window outer OOS evaluation for Part 6B."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import numpy as np
import pandas as pd

from .metrics import classification_metrics, continuous_metrics
from .model_families import FitSpec, fit_continuous, fit_logistic, tune_continuous, tune_logistic
from .preprocessing import FoldPreprocessor, add_calendar_controls, calendar_control_column

TARGET_COLUMNS = {"5D": "target_5d", "10D": "target_10d", "20D": "target_20d", "ME0": "target_ME0", "ME1": "target_ME1", "ME2": "target_ME2", "ME3": "target_ME3"}
FIXED_PERIODS = {"5D": 5, "10D": 10, "20D": 20}


@dataclass(frozen=True)
class FeatureMeta:
    feature_id: str
    asset: str
    family: str
    eligibility: str
    source_role: str
    allowed_horizons: tuple[str, ...]
    executable: bool
    pit_status: str
    columns: tuple[str, ...]


def load_feature_metadata(root: Path) -> dict[str, FeatureMeta]:
    from src.modeling.registry import load_feature_registry
    lineage = pd.read_csv(root / "analysis/modeling/part6a/matrix_feature_lineage.csv")
    eligibility = pd.read_csv(root / "analysis/modeling/part6a/feature_eligibility.csv")
    executable = dict(zip(eligibility.feature_id, eligibility.executable_for_part6b.astype(str).str.lower().eq("true")))
    by_id = lineage.groupby("feature_id", sort=False)["matrix_column"].apply(lambda s: tuple(s.tolist())).to_dict()
    result = {}
    for item in load_feature_registry():
        result[item.feature_id] = FeatureMeta(
            item.feature_id, item.asset, item.feature_family, item.model_eligibility, item.source_role,
            tuple(item.allowed_horizons), bool(executable.get(item.feature_id, False)), item.PIT_status,
            tuple(by_id.get(item.feature_id, ())),
        )
    return result


def target_sessions(matrix: pd.DataFrame, target: str) -> pd.Series:
    dates = pd.to_datetime(matrix["observation_time"], utc=True)
    if target in FIXED_PERIODS:
        return dates.shift(-FIXED_PERIODS[target])
    offset = int(target[-1]); periods = dates.dt.to_period("M")
    month_last = pd.Series(dates.groupby(periods).transform("max").array, index=matrix.index)
    mapping = pd.DataFrame({"period": periods.astype(str), "last": month_last}).drop_duplicates("period").set_index("period")["last"]
    destination = (periods + offset).astype(str)
    return destination.map(mapping)


def feature_groups_for_fold(frame: pd.DataFrame, metadata: dict[str, FeatureMeta], asset: str, target: str, train_mask, validation_mask, minimum_coverage: float, minimum_validation_rows: int) -> tuple[list[str], list[str], list[str]]:
    candidates, available, dropped = [], [], []
    for item in sorted((value for value in metadata.values() if value.asset == asset and value.executable and target in value.allowed_horizons), key=lambda value: value.feature_id):
        candidates.append(item.feature_id)
        columns = [col for col in item.columns if col in frame]
        if not columns:
            dropped.append(item.feature_id); continue
        train_coverage = max(float(frame.loc[train_mask, col].notna().mean()) for col in columns)
        validation_non_null = max(int(frame.loc[validation_mask, col].notna().sum()) for col in columns)
        if train_coverage >= minimum_coverage and validation_non_null >= minimum_validation_rows:
            available.append(item.feature_id)
        else:
            dropped.append(item.feature_id)
    return candidates, available, dropped


def _columns_for_ids(metadata: dict[str, FeatureMeta], ids: list[str], target: str) -> tuple[list[str], list[str]]:
    numeric, categorical = [], []
    for feature_id in ids:
        for column in metadata[feature_id].columns:
            (categorical if column == "regime" else numeric).append(column)
    control = calendar_control_column(target)
    if control is not None:
        numeric.append(control)
    return sorted(set(numeric)), sorted(set(categorical))


def _fit_fold(frame: pd.DataFrame, train_mask, validation_mask, feature_ids: list[str], metadata: dict[str, FeatureMeta], model_id: str, task: str, target: str, config: dict, *, complete_case: bool = False):
    target_col = TARGET_COLUMNS[target]
    train = frame.loc[train_mask & frame[target_col].notna()].copy()
    valid = frame.loc[validation_mask & frame[target_col].notna()].copy()
    numeric, categorical = _columns_for_ids(metadata, feature_ids, target)
    raw_y_train = pd.to_numeric(train[target_col], errors="coerce").to_numpy(dtype=float)
    raw_y_valid = pd.to_numeric(valid[target_col], errors="coerce").to_numpy(dtype=float)
    if len(raw_y_train) < 30 or len(valid) == 0:
        return None
    if not numeric and not categorical:
        if task == "continuous":
            actual = raw_y_valid
            prediction = np.repeat(float(np.mean(raw_y_train)), len(actual))
        else:
            binary_train = (raw_y_train > 0).astype(int)
            if len(np.unique(binary_train)) < 2:
                return None
            actual = (raw_y_valid > 0).astype(int)
            prediction = np.repeat(float(binary_train.mean()), len(actual))
        return {
            "valid": valid, "actual": actual, "prediction": prediction,
            "spec": FitSpec(model_id, {}, "INTERCEPT_ONLY_NO_FEATURES"),
            "coefficient_names": [], "coefficients": np.array([]), "preprocessor": None,
        }
    tuning_frame = train.reset_index(drop=True)
    if task == "continuous":
        spec = tune_continuous(
            model_id, tuning_frame, raw_y_train, numeric, categorical,
            config["hyperparameter_grids"], config["inner_cv_policy"], complete_case=complete_case,
        )
    else:
        binary_for_tuning = (raw_y_train > 0).astype(int)
        if len(np.unique(binary_for_tuning)) < 2:
            return None
        spec = tune_logistic(
            tuning_frame, binary_for_tuning, numeric, categorical,
            config["hyperparameter_grids"], config["inner_cv_policy"], complete_case=complete_case,
        )
    outer_fit = train.set_index(pd.DatetimeIndex(pd.to_datetime(train["observation_time"], utc=True)))
    prep = FoldPreprocessor(numeric, categorical).fit(outer_fit)
    x_train, train_complete, names = prep.transform(train, complete_case=complete_case)
    x_valid, valid_complete, _ = prep.transform(valid, complete_case=complete_case)
    y_train = pd.to_numeric(train[target_col], errors="coerce").to_numpy(dtype=float)
    y_valid = pd.to_numeric(valid[target_col], errors="coerce").to_numpy(dtype=float)
    keep_train = np.isfinite(y_train) & train_complete; keep_valid = np.isfinite(y_valid) & valid_complete
    x_train, y_train = x_train[keep_train], y_train[keep_train]
    x_valid, y_valid = x_valid[keep_valid], y_valid[keep_valid]
    valid = valid.iloc[np.flatnonzero(keep_valid)].copy()
    if len(y_train) < 30 or len(y_valid) == 0:
        return None
    if task == "continuous":
        model = fit_continuous(spec, x_train, y_train); prediction = model.predict(x_valid)
        coefficients = np.asarray(getattr(model, "coef_", np.full(len(names), np.nan))).ravel()
        actual = y_valid
    else:
        binary_train, binary_valid = (y_train > 0).astype(int), (y_valid > 0).astype(int)
        if len(np.unique(binary_train)) < 2:
            return None
        model = fit_logistic(spec, x_train, binary_train); prediction = model.predict_proba(x_valid)[:, 1]
        coefficients = np.asarray(model.coef_).ravel(); actual = binary_valid
    return {
        "valid": valid, "actual": actual, "prediction": np.asarray(prediction), "spec": spec,
        "coefficient_names": names, "coefficients": coefficients, "preprocessor": prep,
    }


def run_model_competition(asset: str, matrix: pd.DataFrame, folds: pd.DataFrame, metadata: dict[str, FeatureMeta], config: dict):
    frame = add_calendar_controls(matrix)
    frame["observation_time"] = pd.to_datetime(frame["observation_time"], utc=True)
    performance, predictions, coefficients, registry = [], [], [], []
    for target in TARGET_COLUMNS:
        sessions = target_sessions(frame, target)
        for fold in folds.itertuples(index=False):
            train_mask = frame["observation_time"].between(pd.Timestamp(fold.train_start, tz="UTC"), pd.Timestamp(fold.train_end, tz="UTC"))
            valid_mask = frame["observation_time"].between(pd.Timestamp(fold.validation_start, tz="UTC"), pd.Timestamp(fold.validation_end, tz="UTC"))
            candidates, available, dropped = feature_groups_for_fold(frame, metadata, asset, target, train_mask, valid_mask, config["minimum_feature_coverage"], config["minimum_validation_rows"])
            core = [fid for fid in available if metadata[fid].eligibility == "CORE_CANDIDATE"]
            target_col = TARGET_COLUMNS[target]
            train_y = pd.to_numeric(frame.loc[train_mask, target_col], errors="coerce").dropna()
            valid_index = frame.index[valid_mask & frame[target_col].notna()]
            if train_y.empty or len(valid_index) == 0:
                continue
            y_valid = pd.to_numeric(frame.loc[valid_index, target_col], errors="coerce").to_numpy(float)
            benchmark_specs = [
                ("B0_ZERO", "continuous", np.zeros(len(y_valid))),
                ("B1_EXPANDING_MEAN", "continuous", np.repeat(float(train_y.mean()), len(y_valid))),
                ("B2_BASE_RATE", "direction", np.repeat(float((train_y > 0).mean()), len(y_valid))),
            ]
            for model_id, task, pred in benchmark_specs:
                actual = y_valid if task == "continuous" else (y_valid > 0).astype(int)
                for idx, actual_value, predicted in zip(valid_index, actual, pred):
                    predictions.append(_prediction_row(frame, sessions, idx, asset, target, actual_value, predicted, fold.fold_id, model_id, "BENCHMARK", fold.train_end, task))
                metrics = continuous_metrics(actual, pred) if task == "continuous" else classification_metrics(actual, pred)
                performance.append(_performance_row(asset, target, task, model_id, "BENCHMARK", fold.fold_id, metrics, candidates, [], dropped, "NO_TUNING", {}))
                registry.append(_registry_row(asset, target, task, model_id, "BENCHMARK", fold.fold_id, [], candidates, dropped, "NO_TUNING", {}))
            for variant, ids in [("CORE_ONLY", core), ("ALL_EXECUTABLE", available)]:
                for model_id in ["OLS", "RIDGE", "ELASTIC_NET"]:
                    result = _fit_fold(frame, train_mask, valid_mask, ids, metadata, model_id, "continuous", target, config)
                    if result is None: continue
                    _append_result(result, frame, sessions, predictions, performance, coefficients, registry, metadata, asset, target, "continuous", model_id, variant, fold, candidates, ids, dropped)
                result = _fit_fold(frame, train_mask, valid_mask, ids, metadata, "LOGISTIC_L2", "direction", target, config)
                if result is not None:
                    _append_result(result, frame, sessions, predictions, performance, coefficients, registry, metadata, asset, target, "direction", "LOGISTIC_L2", variant, fold, candidates, ids, dropped)
    return map(pd.DataFrame, [performance, predictions, coefficients, registry])


def _prediction_row(frame, sessions, idx, asset, target, actual, prediction, fold_id, model_id, variant, training_end, task):
    session = sessions.loc[idx]
    return {"asset": asset, "target": target, "task": task, "observation_time": frame.loc[idx, "observation_time"].isoformat(), "target_session": session.isoformat() if pd.notna(session) else "", "actual": float(actual), "prediction": float(prediction), "fold_id": fold_id, "model_id": model_id, "variant_id": variant, "training_end": str(training_end)}


def _performance_row(asset, target, task, model_id, variant, fold_id, metrics, candidates, used, dropped, tuning_status, params):
    row = {"asset": asset, "target": target, "task": task, "model_family": model_id, "variant": variant, "fold_id": fold_id, "candidate_features": ";".join(candidates), "available_features": ";".join(used), "used_features": ";".join(used), "dropped_for_coverage": ";".join(dropped), "tuning_status": tuning_status, "selected_hyperparameters": json.dumps(params, sort_keys=True)}
    row.update(metrics); return row


def _registry_row(asset, target, task, model_id, variant, fold_id, used, candidates, dropped, tuning_status, params):
    return {"asset": asset, "target": target, "task": task, "model_id": model_id, "variant_id": variant, "fold_id": fold_id, "candidate_features": ";".join(candidates), "used_features": ";".join(used), "dropped_for_coverage": ";".join(dropped), "tuning_status": tuning_status, "selected_hyperparameters": json.dumps(params, sort_keys=True), "random_seed": 42}


def _append_result(result, frame, sessions, predictions, performance, coefficients, registry, metadata, asset, target, task, model_id, variant, fold, candidates, ids, dropped):
    valid = result["valid"]
    for idx, actual, predicted in zip(valid.index, result["actual"], result["prediction"]):
        predictions.append(_prediction_row(frame, sessions, idx, asset, target, actual, predicted, fold.fold_id, model_id, variant, fold.train_end, task))
    metrics = continuous_metrics(result["actual"], result["prediction"]) if task == "continuous" else classification_metrics(result["actual"], result["prediction"])
    performance.append(_performance_row(asset, target, task, model_id, variant, fold.fold_id, metrics, candidates, ids, dropped, result["spec"].tuning_status, result["spec"].params))
    registry.append(_registry_row(asset, target, task, model_id, variant, fold.fold_id, ids, candidates, dropped, result["spec"].tuning_status, result["spec"].params))
    for name, value in zip(result["coefficient_names"], result["coefficients"]):
        feature_id = next((fid for fid in ids if name.split("=")[0] in metadata[fid].columns), "CALENDAR_CONTROL")
        coefficients.append({"asset": asset, "target": target, "task": task, "model_family": model_id, "variant": variant, "fold_id": fold.fold_id, "feature_id": feature_id, "coefficient_name": name, "coefficient": float(value), "sign": int(np.sign(value)), "absolute_magnitude": float(abs(value)), "nonzero": bool(abs(value) > 1e-12)})


def run_incremental_tests(asset: str, matrix: pd.DataFrame, folds: pd.DataFrame, metadata: dict[str, FeatureMeta], config: dict, *, unit: str = "feature", fit_cache: dict | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    frame = add_calendar_controls(matrix); frame["observation_time"] = pd.to_datetime(frame["observation_time"], utc=True)
    fit_cache = {} if fit_cache is None else fit_cache
    detail, fold_rows = [], []
    for target in TARGET_COLUMNS:
        sessions = target_sessions(frame, target)
        eligible_meta = [m for m in metadata.values() if m.asset == asset and m.executable and target in m.allowed_horizons]
        group_values = sorted({m.feature_id if unit == "feature" else m.family for m in eligible_meta})
        for group in group_values:
            for task, model_id in [("continuous", "RIDGE"), ("direction", "LOGISTIC_L2")]:
                for fold in folds.itertuples(index=False):
                    train_mask = frame["observation_time"].between(pd.Timestamp(fold.train_start, tz="UTC"), pd.Timestamp(fold.train_end, tz="UTC"))
                    valid_mask = frame["observation_time"].between(pd.Timestamp(fold.validation_start, tz="UTC"), pd.Timestamp(fold.validation_end, tz="UTC"))
                    _, available, _ = feature_groups_for_fold(frame, metadata, asset, target, train_mask, valid_mask, config["minimum_feature_coverage"], config["minimum_validation_rows"])
                    core = [fid for fid in available if metadata[fid].eligibility == "CORE_CANDIDATE"]
                    group_ids = [fid for fid in available if (fid if unit == "feature" else metadata[fid].family) == group]
                    registered_core = any((m.feature_id if unit == "feature" else m.family) == group and m.eligibility == "CORE_CANDIDATE" for m in eligible_meta)
                    if registered_core:
                        reference_ids = [fid for fid in core if fid not in group_ids]; candidate_ids = core
                        comparison = "CORE_ONLY_MINUS_VS_CORE_ONLY"
                    else:
                        reference_ids = core; candidate_ids = sorted(set(core + group_ids))
                        comparison = "CORE_ONLY_VS_CORE_PLUS"
                    if not group_ids or candidate_ids == reference_ids:
                        continue
                    ref_key = (target, fold.fold_id, task, tuple(reference_ids))
                    cand_key = (target, fold.fold_id, task, tuple(candidate_ids))
                    if ref_key not in fit_cache:
                        fit_cache[ref_key] = _fit_fold(frame, train_mask, valid_mask, reference_ids, metadata, model_id, task, target, config)
                    if cand_key not in fit_cache:
                        fit_cache[cand_key] = _fit_fold(frame, train_mask, valid_mask, candidate_ids, metadata, model_id, task, target, config)
                    reference, candidate = fit_cache[ref_key], fit_cache[cand_key]
                    if reference is None or candidate is None: continue
                    ref_map = {idx: (a, p) for idx, a, p in zip(reference["valid"].index, reference["actual"], reference["prediction"])}
                    cand_map = {idx: (a, p) for idx, a, p in zip(candidate["valid"].index, candidate["actual"], candidate["prediction"])}
                    common = sorted(set(ref_map) & set(cand_map)); improvements = []
                    for idx in common:
                        actual, ref_pred = ref_map[idx]; _, cand_pred = cand_map[idx]
                        ref_loss = (actual - ref_pred) ** 2; cand_loss = (actual - cand_pred) ** 2
                        improvement = float(ref_loss - cand_loss); improvements.append(improvement)
                        detail.append({"asset": asset, "target": target, "task": task, "unit_type": unit, "unit_id": group, "fold_id": fold.fold_id, "observation_time": frame.loc[idx, "observation_time"].isoformat(), "target_session": sessions.loc[idx].isoformat() if pd.notna(sessions.loc[idx]) else "", "reference_loss": float(ref_loss), "candidate_loss": float(cand_loss), "loss_improvement": improvement, "comparison": comparison})
                    if improvements:
                        fold_rows.append({"asset": asset, "target": target, "task": task, "unit_type": unit, "unit_id": group, "fold_id": fold.fold_id, "n": len(improvements), "loss_improvement": float(np.mean(improvements)), "direction": "POSITIVE" if np.mean(improvements) > 0 else "NON_POSITIVE"})
    return pd.DataFrame(detail), pd.DataFrame(fold_rows)


def run_missingness_sensitivity(asset: str, matrix: pd.DataFrame, folds: pd.DataFrame, metadata: dict[str, FeatureMeta], config: dict) -> pd.DataFrame:
    frame = add_calendar_controls(matrix); frame["observation_time"] = pd.to_datetime(frame["observation_time"], utc=True)
    rows = []
    for target in TARGET_COLUMNS:
        fold_losses = {"MEDIAN_IMPUTATION": [], "COMPLETE_CASE": []}
        for fold in folds.itertuples(index=False):
            train_mask = frame["observation_time"].between(pd.Timestamp(fold.train_start, tz="UTC"), pd.Timestamp(fold.train_end, tz="UTC"))
            valid_mask = frame["observation_time"].between(pd.Timestamp(fold.validation_start, tz="UTC"), pd.Timestamp(fold.validation_end, tz="UTC"))
            _, available, _ = feature_groups_for_fold(frame, metadata, asset, target, train_mask, valid_mask, config["minimum_feature_coverage"], config["minimum_validation_rows"])
            for method, complete in [("MEDIAN_IMPUTATION", False), ("COMPLETE_CASE", True)]:
                result = _fit_fold(frame, train_mask, valid_mask, available, metadata, "RIDGE", "continuous", target, config, complete_case=complete)
                if result is not None and (not complete or len(result["actual"]) >= config["minimum_complete_case_rows"]):
                    loss = (result["actual"] - result["prediction"]) ** 2
                    fold_losses[method].extend(loss.tolist())
        imputed = float(np.mean(fold_losses["MEDIAN_IMPUTATION"])) if fold_losses["MEDIAN_IMPUTATION"] else np.nan
        complete = float(np.mean(fold_losses["COMPLETE_CASE"])) if fold_losses["COMPLETE_CASE"] else np.nan
        rows.append({"asset": asset, "target": target, "task": "continuous", "model_family": "RIDGE", "variant": "ALL_EXECUTABLE", "median_imputation_n": len(fold_losses["MEDIAN_IMPUTATION"]), "median_imputation_mse": imputed, "complete_case_n": len(fold_losses["COMPLETE_CASE"]), "complete_case_mse": complete, "conclusion_materially_changed": bool(np.isfinite(complete) and np.isfinite(imputed) and abs(complete - imputed) > .25 * max(abs(imputed), 1e-12)), "status": "AVAILABLE" if np.isfinite(complete) else "INSUFFICIENT_SAMPLE"})
    return pd.DataFrame(rows)
