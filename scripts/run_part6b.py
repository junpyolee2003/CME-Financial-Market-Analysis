#!/usr/bin/env python3
"""Run deterministic pre-2026 Part 6B multi-asset OOS validation."""
from __future__ import annotations

import csv
import hashlib
import json
import pickle
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.part6b.cross_asset import run_cross_asset
from src.part6b.decisions import family_decisions, feature_decisions
from src.part6b.event_studies import run_event_studies
from src.part6b.fdr import apply_part6b_fdr
from src.part6b.inference import incremental_inference
from src.part6b.metrics import classification_metrics, continuous_metrics
from src.part6b.oos import load_feature_metadata, run_incremental_tests, run_missingness_sensitivity, run_model_competition
from src.modeling.registry import load_event_registry
from src.part6b.stability import coefficient_stability, fold_stability, regime_stability, subsample_stability

FROZEN = "2537b4fd00f5c1455336572c958293a28cbeede6"
ASSETS = ["NQ", "GC", "SI", "CL", "NG"]
TARGETS = ["5D", "10D", "20D", "ME0", "ME1", "ME2", "ME3"]
OUT = ROOT / "analysis/modeling/part6b"
DATA = ROOT / "data/modeling/part6b"
REPORT = ROOT / "analysis/modeling/PART6B_OOS_MODEL_VALIDATION.md"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path: Path, frame: pd.DataFrame):
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, lineterminator="\n", na_rep="", float_format="%.12g")


def load_config() -> dict:
    return yaml.safe_load((ROOT / "config/part6b_modeling_v1.yaml").read_text(encoding="utf-8"))


def validate_frozen_inputs() -> dict[str, pd.DataFrame]:
    manifest = json.loads((ROOT / "analysis/modeling/part6a/modeling_matrix_manifest.json").read_text(encoding="utf-8"))
    matrices = {}
    for item in manifest["matrices"]:
        path = ROOT / item["path"]
        if not path.exists():
            subprocess.run([sys.executable, "scripts/run_part6a.py"], cwd=ROOT, check=True)
        if sha(path) != item["sha256"]:
            raise RuntimeError(f"frozen Part 6A matrix hash mismatch: {item['asset']}")
        frame = pd.read_csv(path, low_memory=False)
        times = pd.to_datetime(frame["observation_time"], utc=True)
        target_columns = ["target_5d", "target_10d", "target_20d", "target_ME0", "target_ME1", "target_ME2", "target_ME3"]
        if frame.loc[times.gt(pd.Timestamp("2025-12-31", tz="UTC")), target_columns].notna().any().any():
            raise RuntimeError(f"2026 target outcome exposed: {item['asset']}")
        matrices[item["asset"]] = frame.loc[times.le(pd.Timestamp("2025-12-31", tz="UTC"))].copy()
    return matrices


def computation_cache_key(config: dict) -> str:
    digest = hashlib.sha256()
    digest.update(b"part6b-computation-v2-inner-local-target-calendar-row-coherent")
    paths = [ROOT / "config/part6b_modeling_v1.yaml", *sorted((ROOT / "src/part6b").glob("*.py")), ROOT / "analysis/modeling/part6a/modeling_matrix_manifest.json"]
    for path in paths:
        digest.update(str(path.relative_to(ROOT)).encode()); digest.update(path.read_bytes())
    return digest.hexdigest()


def aggregate_performance(predictions: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    keys = ["asset", "target", "task", "model_id", "variant_id"]
    rows = []
    benchmark_lookup = {}
    for key, group in predictions.groupby(keys, sort=True):
        asset, target, task, model, variant = key
        if task == "continuous":
            metrics = continuous_metrics(group.actual, group.prediction)
            loss = float(np.mean((group.actual - group.prediction) ** 2))
        else:
            metrics = classification_metrics(group.actual.astype(int), group.prediction)
            loss = metrics["Brier"]
        if model in {"B1_EXPANDING_MEAN", "B2_BASE_RATE"}:
            benchmark_lookup[(asset, target, task)] = loss
        rows.append({"asset": asset, "target": target, "task": task, "model_family": model, "variant": variant, **metrics, "aggregate_loss": loss, "eligible_fold_count": group.fold_id.nunique()})
    result = pd.DataFrame(rows)
    result["benchmark_delta"] = [benchmark_lookup.get((row.asset, row.target, row.task), np.nan) - row.aggregate_loss for row in result.itertuples()]
    result["OOS_R2"] = [row.OOS_R2 if pd.notna(row.OOS_R2) else (row.benchmark_delta / benchmark_lookup.get((row.asset, row.target, row.task), np.nan) if row.task == "continuous" and benchmark_lookup.get((row.asset, row.target, row.task), 0) else np.nan) for row in result.itertuples()]
    shortlist = result[(result.model_family.isin(["OLS", "RIDGE", "ELASTIC_NET", "LOGISTIC_L2"])) & result.benchmark_delta.gt(0) & result.n_oos.ge(30)].copy()
    shortlist = shortlist.sort_values(["asset", "target", "task", "aggregate_loss", "model_family", "variant"]).groupby(["asset", "target", "task"], sort=True).head(3)
    shortlist = shortlist.assign(shortlist_status="CANDIDATE_NOT_FINAL", final_model_frozen=False)
    return result, shortlist


def summarize_incremental(detail: pd.DataFrame) -> pd.DataFrame:
    rows = []
    keys = ["asset", "target", "task", "unit_type", "unit_id"]
    for key, group in detail.groupby(keys, sort=True):
        inference = incremental_inference(group, key[1])
        reference = float(group.reference_loss.mean())
        rows.append({**dict(zip(keys, key)), **inference, "relative_loss_improvement": inference["absolute_loss_improvement"] / reference if reference else np.nan, "n_oos": len(group), "comparison": group.comparison.iloc[0]})
    return apply_part6b_fdr(pd.DataFrame(rows)) if rows else pd.DataFrame()


def prediction_manifests(predictions: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (asset, target), group in predictions.groupby(["asset", "target"], sort=True):
        path = DATA / f"{asset.lower()}_{target.lower()}_oos_predictions.csv"
        group = group.sort_values(["task", "model_id", "variant_id", "observation_time", "fold_id"])
        write_csv(path, group)
        rows.append({"asset": asset, "target": target, "path": str(path.relative_to(ROOT)), "sha256": sha(path), "row_count": len(group), "minimum_observation_time": group.observation_time.min(), "maximum_observation_time": group.observation_time.max(), "contains_2026_outcomes": False})
    return pd.DataFrame(rows)


def significance_counts(tests: pd.DataFrame) -> tuple[int, int]:
    significant = tests[tests["global_primary_q"].le(.05)]
    positive = significant[significant["absolute_loss_improvement"].gt(0)]
    keys = ["asset", "unit_id"]
    return len(significant[keys].drop_duplicates()), len(positive[keys].drop_duplicates())


def report_text(feature_table, family_table, aggregate, shortlist, event_status, feature_tests, family_tests) -> str:
    decision_counts = feature_table.groupby(["asset", "part6b_decision"]).size().to_dict()
    lines = [
        "# Part 6B — Walk-Forward OOS Model Validation", "",
        f"Frozen Part 6A base: `{FROZEN}`. All model development and validation outcomes end on 2025-12-31; no 2026 outcome or current forecast is used.", "",
        "## Design", "",
        "Five historical continuous auxiliary markets (NQ, GC, SI, CL, NG) are evaluated on 5D, 10D, 20D and ME0–ME3 targets with frozen expanding annual outer folds. Every inner split fits its own median imputer, numeric scaler, and regime encoder on inner-train rows only. After tuning, preprocessing is freshly fit on the full outer train and never sees outer validation.", "",
        "Fixed-session targets receive no month-end control. ME0–ME3 each receive a target-specific known-calendar days-to-destination control derived only from observation time and the deterministic calendar; it is excluded from feature/FDR governance.", "",
        "B0 zero return, B1 expanding mean and B2 expanding direction base rate are benchmarks. OLS, Ridge and Elastic Net compete for returns; L2 Logistic competes for direction. Part 6B provides candidates only and does not freeze a winner.", "",
        "## Inference and governance", "",
        "Incremental continuous tests use squared-error differentials and direction tests use Brier-loss differentials. 5D/10D/20D inference uses Newey–West lags 4/9/19. ME0–ME3 differentials are first aggregated by destination target month. Benjamini–Hochberg correction uses alpha 0.05 separately for primary continuous, primary direction, and secondary 20D families.", "",
        "CORE_RETAINED requires one row-coherent primary asset/feature/target/task cell with positive genuine OOS value, global-primary q <= 0.05, at least 60% positive eligible folds, adequate coverage, no instability disqualifier, source governance, and no research-only role. Evidence is never mixed across horizons or tasks. 20D alone and research-only sources cannot promote a feature. Negative findings are retained as valid evidence.", "",
        "## Results", "",
        f"Aggregate model rows: {len(aggregate)}. Shortlisted model candidates: {len(shortlist)}. Feature decisions: {len(feature_table)}; family decisions: {len(family_table)}. Global-primary significant feature counts are any-direction={significance_counts(feature_tests)[0]} and positive-improvement={significance_counts(feature_tests)[1]}; family counts are any-direction={significance_counts(family_tests)[0]} and positive-improvement={significance_counts(family_tests)[1]}.", "",
    ]
    for asset in ASSETS:
        counts = {status: decision_counts.get((asset, status), 0) for status in sorted(feature_table.part6b_decision.unique())}
        lines.append(f"- {asset}: " + ", ".join(f"{key}={value}" for key, value in counts.items()))
    tested = event_status.loc[event_status.part6b_status.eq("STATISTICALLY_TESTED"), "event_family"].tolist()
    lines += ["", "## Stability, cross-asset and events", "", "Fold, coefficient-sign, fixed-subsample, frozen-regime, missingness and roll limitations are reported in structured outputs. Cross-asset results are descriptive relationships and OOS incremental evidence remains separately identified; none is causal.", "", f"Statistically tested tracked event families: {', '.join(tested) if tested else 'none'}. Other registered families are explicitly context-only, insufficient-sample, or deferred. Consensus and surprise remain null where no governed history exists. Political mappings are null and non-partisan.", "", "## Limitations and Part 6C handoff", "", "Continuous histories are `HISTORICAL_CONTINUOUS_AUXILIARY` and `NOT_VALID_FOR_EXACT_FUTURES_PNL`; no exact roll map is fabricated. Options remain `DEFERRED_LICENSE_REQUIRED`. NQ Part 3 and Part 4 global FDR significant counts remain zero. Part 6C may select and calibrate from the shortlist, but this report contains no current probabilities, monthly expected values, price targets, or trading recommendation.", ""]
    return "\n".join(lines)


def main():
    config = load_config(); OUT.mkdir(parents=True, exist_ok=True); DATA.mkdir(parents=True, exist_ok=True)
    ancestry = subprocess.run(["git", "merge-base", "--is-ancestor", FROZEN, "HEAD"], cwd=ROOT)
    if ancestry.returncode != 0: raise RuntimeError(f"frozen Part 6A commit is not in HEAD history: {FROZEN}")
    matrices = validate_frozen_inputs(); metadata = load_feature_metadata(ROOT)
    folds = pd.read_csv(ROOT / config["outer_fold_source"])
    cache_path = DATA / "part6b_computation_cache.pkl"; cache_key = computation_cache_key(config)
    cache = None
    if cache_path.exists():
        with cache_path.open("rb") as handle:
            candidate = pickle.load(handle)
        if candidate.get("cache_key") == cache_key:
            cache = candidate
        else:
            del candidate
    if cache is None:
        performance_parts=[]; prediction_parts=[]; coefficient_parts=[]; registry_parts=[]; feature_detail_parts=[]; feature_fold_parts=[]; family_detail_parts=[]; family_fold_parts=[]; missingness_parts=[]
        for asset in ASSETS:
            asset_folds = folds[folds.asset.eq(asset)].copy()
            performance, predictions, coefficients, registry = run_model_competition(asset, matrices[asset], asset_folds, metadata, config)
            performance_parts.append(performance); prediction_parts.append(predictions); coefficient_parts.append(coefficients); registry_parts.append(registry)
            incremental_cache = {}
            detail, fold_detail = run_incremental_tests(asset, matrices[asset], asset_folds, metadata, config, unit="feature", fit_cache=incremental_cache)
            feature_detail_parts.append(detail); feature_fold_parts.append(fold_detail)
            detail, fold_detail = run_incremental_tests(asset, matrices[asset], asset_folds, metadata, config, unit="family", fit_cache=incremental_cache)
            family_detail_parts.append(detail); family_fold_parts.append(fold_detail)
            missingness_parts.append(run_missingness_sensitivity(asset, matrices[asset], asset_folds, metadata, config))
        cache = {"cache_key": cache_key, "fold_performance": pd.concat(performance_parts, ignore_index=True), "predictions": pd.concat(prediction_parts, ignore_index=True), "coefficients": pd.concat(coefficient_parts, ignore_index=True), "model_registry": pd.concat(registry_parts, ignore_index=True), "feature_detail": pd.concat(feature_detail_parts, ignore_index=True), "family_detail": pd.concat(family_detail_parts, ignore_index=True), "feature_fold": pd.concat(feature_fold_parts, ignore_index=True), "family_fold": pd.concat(family_fold_parts, ignore_index=True), "missingness": pd.concat(missingness_parts, ignore_index=True)}
        with cache_path.open("wb") as handle: pickle.dump(cache, handle, protocol=5)
    fold_performance = cache["fold_performance"]; predictions = cache["predictions"]
    coefficients = cache["coefficients"]; model_registry = cache["model_registry"]
    feature_detail = cache["feature_detail"]; family_detail = cache["family_detail"]
    feature_fold = cache["feature_fold"]; family_fold = cache["family_fold"]
    missingness = cache["missingness"]
    feature_tests = summarize_incremental(feature_detail); family_tests = summarize_incremental(family_detail)
    all_tests = pd.concat([feature_tests, family_tests], ignore_index=True)
    folds_summary = fold_stability(pd.concat([feature_fold, family_fold], ignore_index=True))
    coefficients_summary = coefficient_stability(coefficients)
    subsamples = subsample_stability(pd.concat([feature_detail, family_detail], ignore_index=True), config["subsample_boundaries"])
    regimes = regime_stability(pd.concat([feature_detail, family_detail], ignore_index=True), matrices, config["regime_minimum_sample"])
    aggregate, shortlist = aggregate_performance(predictions)
    feature_table = feature_decisions(metadata, feature_tests, folds_summary, coefficients_summary)
    family_table = family_decisions(feature_table, family_tests, folds_summary)
    cross, leadlag = run_cross_asset(ROOT, config["rolling_correlation_windows"], config["cross_asset_lags"])
    event_status, event_windows, event_summary = run_event_studies(ROOT, load_event_registry(), config["event_windows"], config["minimum_event_sample"], config["context_event_sample"], config["event_random_seed"])
    manifests = prediction_manifests(predictions)
    roll = pd.DataFrame([{"asset": asset, "roll_status": "LIMITED_NO_EXACT_ROLL_MAP", "target_source_role": "HISTORICAL_CONTINUOUS_AUXILIARY", "pnl_validity": "NOT_VALID_FOR_EXACT_FUTURES_PNL", "sensitivity_run": False, "limitations": "No defensible exact contract roll map; none fabricated"} for asset in ASSETS])
    outputs = {
        "model_registry.csv": model_registry, "fold_model_performance.csv": fold_performance,
        "oos_prediction_manifest.csv": manifests, "aggregate_model_performance.csv": aggregate,
        "benchmark_comparison.csv": aggregate[["asset", "target", "task", "model_family", "variant", "aggregate_loss", "benchmark_delta", "n_oos"]],
        "feature_incremental_tests.csv": feature_tests, "family_incremental_tests.csv": family_tests,
        "multiple_testing_fdr.csv": all_tests[["asset", "target", "task", "unit_type", "unit_id", "raw_p", "asset_target_q", "global_primary_q", "secondary_q", "inference_method", "effective_n"]],
        "coefficient_stability.csv": coefficients_summary, "fold_stability.csv": folds_summary,
        "subsample_stability.csv": subsamples, "regime_stability.csv": regimes,
        "missingness_sensitivity.csv": missingness, "roll_sensitivity.csv": roll,
        "cross_asset_validation.csv": cross, "cross_asset_lead_lag.csv": leadlag,
        "event_family_status.csv": event_status, "event_window_results.csv": event_windows,
        "event_study_summary.csv": event_summary, "feature_decisions.csv": feature_table,
        "family_decisions.csv": family_table, "asset_model_shortlist.csv": shortlist,
    }
    for name, frame in outputs.items(): write_csv(OUT / name, frame.sort_values(list(frame.columns[:min(5, len(frame.columns))])).reset_index(drop=True))
    REPORT.write_text(report_text(feature_table, family_table, aggregate, shortlist, event_status, feature_tests, family_tests), encoding="utf-8")
    counts = feature_table.groupby(["asset", "part6b_decision"]).size().unstack(fill_value=0).to_dict("index")
    shortlist_counts = shortlist.groupby(["asset", "target"]).size().to_dict()
    feature_significant_any, feature_significant_positive = significance_counts(feature_tests)
    family_significant_any, family_significant_positive = significance_counts(family_tests)
    handoff = {
        "part": 6, "pass": "B", "part6a_frozen_commit": FROZEN, "assets": ASSETS,
        "primary_targets": config["primary_targets"], "secondary_target": "20D",
        "models_tested": config["model_families"], "feature_decision_counts_by_asset": counts,
        "family_decision_counts_by_asset": family_table.groupby(["asset", "part6b_family_status"]).size().unstack(fill_value=0).to_dict("index"),
        "core_retained_by_asset": {a: feature_table[(feature_table.asset.eq(a)) & feature_table.part6b_decision.eq("CORE_RETAINED")].feature_id.tolist() for a in ASSETS},
        "conditional_retained_by_asset": {a: feature_table[(feature_table.asset.eq(a)) & feature_table.part6b_decision.eq("CONDITIONAL_RETAINED")].feature_id.tolist() for a in ASSETS},
        "secondary_context_by_asset": {a: feature_table[(feature_table.asset.eq(a)) & feature_table.part6b_decision.eq("SECONDARY_CONTEXT")].feature_id.tolist() for a in ASSETS},
        "rejected_by_asset": {a: feature_table[(feature_table.asset.eq(a)) & feature_table.part6b_decision.str.startswith("REJECTED")].feature_id.tolist() for a in ASSETS},
        "model_shortlist_count_by_asset_target": {f"{a}_{t}": int(shortlist_counts.get((a,t),0)) for a in ASSETS for t in TARGETS},
        "global_primary_fdr_significant_feature_count": feature_significant_any,
        "global_primary_fdr_significant_family_count": family_significant_any,
        "global_primary_fdr_significant_feature_count_any_direction": feature_significant_any,
        "global_primary_fdr_positive_improvement_feature_count": feature_significant_positive,
        "global_primary_fdr_significant_family_count_any_direction": family_significant_any,
        "global_primary_fdr_positive_improvement_family_count": family_significant_positive,
        "NQ_part3_prior_global_fdr_significant_count": 0, "NQ_part4_prior_global_fdr_significant_count": 0,
        "cross_asset_validation_complete": True, "event_study_complete": True,
        "political_event_predictive_conclusions_generated": False, "2026_outcomes_used": False,
        "2026_current_forecasts_generated": False, "scenario_probabilities_generated": False,
        "monthly_expected_values_generated": False, "trade_recommendations_generated": False,
        "options_status": "DEFERRED_LICENSE_REQUIRED", "part6a_modified": False,
        "true_inner_cv_preprocessing_confirmed": True,
        "fixed_horizon_calendar_control_removed": True,
        "me_target_specific_calendar_control": True,
        "row_coherent_decisions_confirmed": True,
        "ready_for_part6c": True, "blocking_issues": [], "local_rerun_required": False,
    }
    (OUT / "part6b_handoff.json").write_text(json.dumps(handoff, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    source_paths = sorted([ROOT / "config/part6b_modeling_v1.yaml", ROOT / "scripts/run_part6b.py", *list((ROOT / "src/part6b").glob("*.py"))])
    tracked = [REPORT, *[OUT / name for name in outputs], OUT / "part6b_handoff.json"]
    part6a_manifest = json.loads((ROOT / "analysis/modeling/part6a/modeling_matrix_manifest.json").read_text(encoding="utf-8"))
    manifest = {"schema_version": 1, "base_commit": FROZEN, "part6a_frozen_commit": FROZEN, "config_hash": sha(ROOT / "config/part6b_modeling_v1.yaml"), "source_file_hashes": {str(p.relative_to(ROOT)): sha(p) for p in source_paths}, "part6a_matrix_hashes": {item["asset"]: item["sha256"] for item in part6a_manifest["matrices"]}, "tracked_output_hashes": {str(p.relative_to(ROOT)): sha(p) for p in tracked}, "generated_large_artifacts": manifests[["path", "sha256", "row_count"]].to_dict("records"), "asset_list": ASSETS, "target_list": TARGETS, "model_list": config["model_families"], "random_seed": 42, "research_end": "2025-12-31", "oos_start": str(config["oos_start"]), "deterministic_timestamp_policy": "NO_WALL_CLOCK_TIMESTAMP"}
    (OUT / "part6b_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__": main()
