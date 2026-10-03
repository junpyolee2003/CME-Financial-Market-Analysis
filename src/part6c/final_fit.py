"""Final selected-family fitting on all eligible pre-2026 development data."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.part6b.model_families import FitSpec, fit_continuous, fit_logistic, tune_continuous, tune_logistic
from src.part6b.oos import TARGET_COLUMNS, FeatureMeta, _columns_for_ids
from src.part6b.preprocessing import FoldPreprocessor, add_calendar_controls


def final_feature_ids(frame: pd.DataFrame, metadata: dict[str, FeatureMeta], asset: str, target: str, variant: str, minimum_coverage: float) -> list[str]:
    rows = []
    for item in metadata.values():
        if item.asset != asset or not item.executable or target not in item.allowed_horizons:
            continue
        if variant == "CORE_ONLY" and item.eligibility != "CORE_CANDIDATE":
            continue
        columns = [column for column in item.columns if column in frame]
        if columns and max(float(frame[column].notna().mean()) for column in columns) >= minimum_coverage:
            rows.append(item.feature_id)
    return sorted(rows)


def fit_final_component(component: pd.Series, matrix: pd.DataFrame, metadata: dict[str, FeatureMeta], config: dict) -> dict:
    frame = add_calendar_controls(matrix.copy())
    frame["observation_time"] = pd.to_datetime(frame["observation_time"], utc=True)
    development = frame[frame.observation_time.le(pd.Timestamp(config["research_end"], tz="UTC"))].copy()
    target_column = TARGET_COLUMNS[component.target]
    train = development[development[target_column].notna()].copy().reset_index(drop=True)
    if train.empty or train.observation_time.max() >= pd.Timestamp("2026-01-01", tz="UTC"):
        raise ValueError(f"invalid final-fit rows: {component.asset}/{component.target}/{component.task}")
    y_return = pd.to_numeric(train[target_column], errors="coerce").to_numpy(float)
    if component.component_type == "BENCHMARK_FALLBACK":
        value = 0.0 if component.model_family == "B0_ZERO" else float(np.mean(y_return)) if component.model_family == "B1_EXPANDING_MEAN" else float(np.mean(y_return > 0))
        return {
            "component_type": component.component_type, "model_family": component.model_family,
            "variant": component.variant, "feature_ids": [], "numeric_columns": [], "categorical_columns": [],
            "preprocessor": None, "model": None, "constant_prediction": value,
            "final_hyperparameters": {}, "tuning_status": "BENCHMARK_NO_FIT",
            "training_rows": len(train), "training_end": train.observation_time.max().isoformat(),
        }
    feature_ids = final_feature_ids(development, metadata, component.asset, component.target, component.variant, config["minimum_feature_coverage"])
    numeric, categorical = _columns_for_ids(metadata, feature_ids, component.target)
    if component.task == "continuous":
        spec = tune_continuous(component.model_family, train, y_return, numeric, categorical, config["hyperparameter_grids"], config["inner_cv_policy"])
        y = y_return
    else:
        y = (y_return > 0).astype(int)
        spec = tune_logistic(train, y, numeric, categorical, config["hyperparameter_grids"], config["inner_cv_policy"])
    fit_frame = train.set_index(pd.DatetimeIndex(train.observation_time))
    preprocessor = FoldPreprocessor(numeric, categorical).fit(fit_frame)
    x, complete, names = preprocessor.transform(train)
    keep = np.isfinite(y) & complete
    if component.task == "continuous": model = fit_continuous(spec, x[keep], y[keep])
    else: model = fit_logistic(spec, x[keep], y[keep])
    return {
        "component_type": component.component_type, "model_family": component.model_family,
        "variant": component.variant, "feature_ids": feature_ids, "numeric_columns": numeric,
        "categorical_columns": categorical, "transformed_columns": names,
        "preprocessor": preprocessor, "model": model, "constant_prediction": None,
        "final_hyperparameters": spec.params, "tuning_status": spec.tuning_status,
        "training_rows": int(keep.sum()), "training_end": train.observation_time.max().isoformat(),
    }


def predict_component(fitted: dict, row: pd.DataFrame, task: str) -> float:
    if fitted["component_type"] == "BENCHMARK_FALLBACK":
        return float(fitted["constant_prediction"])
    x, _, _ = fitted["preprocessor"].transform(row)
    if task == "direction": return float(fitted["model"].predict_proba(x)[:, 1][0])
    return float(fitted["model"].predict(x)[0])


def latest_feature_row(matrix: pd.DataFrame, selected_feature_ids: list[str], metadata: dict[str, FeatureMeta]) -> tuple[pd.DataFrame | None, dict]:
    frame = add_calendar_controls(matrix.copy()); frame["observation_time"] = pd.to_datetime(frame["observation_time"], utc=True)
    target_columns = list(TARGET_COLUMNS.values())
    live = frame[frame.observation_time.ge(pd.Timestamp("2026-01-01", tz="UTC"))].copy()
    if live[target_columns].notna().any().any(): raise ValueError("2026 target outcome present")
    if live.empty: return None, {"status": "NO_USABLE_FEATURE_ROW"}
    columns = sorted({column for fid in selected_feature_ids for column in metadata[fid].columns if column in live})
    usable = live[columns].notna().any(axis=1) if columns else pd.Series(True, index=live.index)
    if not usable.any(): return None, {"status": "NO_USABLE_FEATURE_ROW"}
    row = live.loc[[usable[usable].index[-1]]].copy()
    missing = [fid for fid in selected_feature_ids if not any(pd.notna(row.iloc[0].get(column)) for column in metadata[fid].columns)]
    references, available = {}, {}
    for fid in selected_feature_ids:
        refs, times = [], []
        for column in metadata[fid].columns:
            ref_column, available_column = f"{column}__reference_date", f"{column}__available_at"
            if ref_column in row and pd.notna(row.iloc[0][ref_column]): refs.append(str(row.iloc[0][ref_column]))
            if available_column in row and pd.notna(row.iloc[0][available_column]): times.append(str(row.iloc[0][available_column]))
        references[fid] = max(refs) if refs else None
        available[fid] = max(times) if times else None
    return row, {
        "status": "FEATURE_ONLY_INFERENCE_AVAILABLE", "forecast_as_of": row.iloc[0].observation_time.isoformat(),
        "feature_cutoff_time": str(row.iloc[0].feature_cutoff_time),
        "latest_input_reference_dates": references, "latest_input_available_at": available,
        "missing_input_count": len(missing), "missing_input_ids": missing,
    }
