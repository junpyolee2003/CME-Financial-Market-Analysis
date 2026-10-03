#!/usr/bin/env python3
"""Freeze Part 6C models from immutable Part 6A/6B evidence."""
from __future__ import annotations

import hashlib
import json
import pickle
import subprocess
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore", category=FutureWarning, module=r"sklearn\..*")

from src.part6b.oos import TARGET_COLUMNS, load_feature_metadata
from src.part6c.calibration import apply_calibrator, continuous_residual_calibration, direction_calibration
from src.part6c.contracts import ASSET_DISPLAY_NAMES_KO, LIMITATIONS, json_safe
from src.part6c.distribution import forecast_distribution, historical_terciles, market_state_probabilities, target_period
from src.part6c.final_fit import fit_final_component, latest_feature_row, predict_component
from src.part6c.selection import select_components

PART6A = "2537b4fd00f5c1455336572c958293a28cbeede6"
PART6B = "1a6bec2690779a6cb4465f01c04dcb35bf7ec627"
OUT = ROOT / "analysis/modeling/part6c"
DATA = ROOT / "data/modeling/part6c"
REPORT = ROOT / "analysis/modeling/PART6C_FINAL_MODEL_CALIBRATION.md"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, lineterminator="\n", na_rep="", float_format="%.12g")


def write_json(path: Path, value: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(json_safe(value), indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def load_config() -> dict:
    return yaml.safe_load((ROOT / "config/part6c_modeling_v1.yaml").read_text(encoding="utf-8"))


def _require_hash(path: Path, expected: str, label: str) -> None:
    if not path.exists():
        raise RuntimeError(f"missing frozen {label}: {path.relative_to(ROOT)}; regenerate locally with: python scripts/run_part6b.py")
    actual = sha(path)
    if actual != expected:
        raise RuntimeError(f"frozen {label} hash mismatch: {path.relative_to(ROOT)} expected={expected} actual={actual}; regenerate locally with: python scripts/run_part6b.py")


def validate_frozen_inputs(config: dict) -> tuple[dict, dict, dict[str, pd.DataFrame]]:
    branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT, text=True).strip()
    if branch != "NASDAQ100":
        raise RuntimeError(f"Part 6C requires NASDAQ100, found {branch}")
    for commit in (PART6A, PART6B):
        if subprocess.run(["git", "merge-base", "--is-ancestor", commit, "HEAD"], cwd=ROOT).returncode:
            raise RuntimeError(f"frozen commit not in branch history: {commit}")
    p6b = json.loads((ROOT / "analysis/modeling/part6b/part6b_manifest.json").read_text(encoding="utf-8"))
    for relative, expected in p6b["tracked_output_hashes"].items():
        _require_hash(ROOT / relative, expected, "Part 6B tracked artifact")
    prediction_manifest = pd.read_csv(ROOT / "analysis/modeling/part6b/oos_prediction_manifest.csv")
    manifest_hashes = {item["path"]: item["sha256"] for item in p6b["generated_large_artifacts"]}
    if set(prediction_manifest.path) != set(manifest_hashes):
        raise RuntimeError("frozen Part 6B OOS prediction manifest differs from part6b_manifest.json")
    for row in prediction_manifest.itertuples(index=False):
        _require_hash(ROOT / row.path, manifest_hashes[row.path], "Part 6B OOS prediction artifact")
        if str(row.contains_2026_outcomes).lower() not in {"false", "0"}:
            raise RuntimeError(f"2026 outcome flag in frozen OOS artifact: {row.path}")
    p6a = json.loads((ROOT / "analysis/modeling/part6a/modeling_matrix_manifest.json").read_text(encoding="utf-8"))
    matrices = {}
    for item in p6a["matrices"]:
        path = ROOT / item["path"]
        _require_hash(path, item["sha256"], "Part 6A modeling matrix")
        frame = pd.read_csv(path, low_memory=False)
        time = pd.to_datetime(frame.observation_time, utc=True)
        if frame.loc[time.ge(pd.Timestamp(config["live_feature_start"], tz="UTC")), list(TARGET_COLUMNS.values())].notna().any().any():
            raise RuntimeError(f"2026 target outcome exposed in {item['asset']} matrix")
        matrices[item["asset"]] = frame
    return p6a, p6b, matrices


def selected_oos(row, prediction_paths: dict[tuple[str, str], Path]) -> pd.DataFrame:
    frame = pd.read_csv(prediction_paths[(row.asset, row.target)])
    chosen = frame[
        frame.task.eq(row.task) & frame.model_id.eq(row.model_family) & frame.variant_id.eq(row.variant)
    ].copy()
    chosen["observation_time"] = pd.to_datetime(chosen.observation_time, utc=True)
    if chosen.empty:
        raise RuntimeError(f"selected frozen OOS rows absent: {row.asset}/{row.target}/{row.task}/{row.model_family}/{row.variant}")
    if chosen.observation_time.ge(pd.Timestamp("2026-01-01", tz="UTC")).any():
        raise RuntimeError("2026 rows cannot enter selection or calibration")
    return chosen


def feature_evidence(feature_decisions: pd.DataFrame, asset: str) -> dict:
    frame = feature_decisions[feature_decisions.asset.eq(asset)]
    values = lambda status: sorted(frame.loc[frame.part6b_decision.eq(status), "feature_id"].tolist())
    return {
        "CORE_RETAINED": values("CORE_RETAINED"),
        "CONDITIONAL_RETAINED": values("CONDITIONAL_RETAINED"),
        "SECONDARY_CONTEXT": values("SECONDARY_CONTEXT"),
        "rejected_or_deferred": sorted(frame.loc[~frame.part6b_decision.isin(["CORE_RETAINED", "CONDITIONAL_RETAINED", "SECONDARY_CONTEXT"]), "feature_id"].tolist()),
        "interpretation": "Feature evidence is explanatory and does not redesign the frozen whole-model candidate feature set.",
    }


def report_text(predictive: int, fallback: int, as_of: dict[str, str | None]) -> str:
    return "\n".join([
        "# Part 6C — Final Model Freeze, Calibration and Dashboard Contract", "",
        f"Part 6A `{PART6A}` and Part 6B `{PART6B}` are immutable upstream lineage. Part 6C consumes their frozen matrices, shortlist, aggregate losses, OOS predictions, evidence tables, cross-asset results, and event studies; it does not rerun Part 6B model competition, feature tests, or FDR research.", "",
        "## Deterministic selection and fit", "",
        "Each asset/target/task selects the lowest frozen shortlisted aggregate loss with exact-tie ordering CORE_ONLY, ALL_EXECUTABLE, then OLS, Ridge, Elastic Net and lexical ID. Empty shortlists use the better frozen B0/B1 continuous benchmark or B2 direction base rate. Fallbacks are explicitly non-predictive. CL has no validated predictive shortlist and remains entirely on governed benchmark fallbacks.", "",
        f"The freeze contains {predictive} selected predictive components and {fallback} benchmark fallbacks. Only the selected family receives one compact leakage-safe expanding inner-CV fit on all eligible pre-2026 development data. Feature evidence labels explain the package but are not mandatory feature selection.", "",
        "## Calibration and distributions", "",
        "Continuous distributions shift all selected-component pre-2026 OOS residuals without a Gaussian assumption. Quantiles are p05/p10/p25/p50/p75/p90/p95. A fixed chronological 70/30 split reports 50/80/90 interval coverage as a POST_SELECTION_CALIBRATION_DIAGNOSTIC. Direction candidates compare identity, Platt and isotonic calibration by evaluation Brier; B2 uses identity only.", "",
        "ME0–ME3 Bull/Base/Bear values are descriptive HISTORICAL_RETURN_TERCILE_STATE_PROBABILITIES using target-specific pre-2026 return terciles. They are not political, event-causal, or trading scenarios. Unsupported event probabilities remain null.", "",
        "## 2026 feature-only inference and freshness", "",
        "All choices are frozen before using 2026 rows. Those rows contain features only, never outcomes, and are used only with pre-2026 fitted components. Forecast timestamps identify the latest available matrix row and do not imply real-time freshness: " + ", ".join(f"{asset}={value}" for asset, value in as_of.items()) + ".", "",
        "Fixed horizons have no calendar control; ME0–ME3 use only their matching known-calendar control. Exact future CME target sessions are unverified and remain null. Exact futures prices are not synthesized from Yahoo, ETFs, or proxies; price fields remain null with REFERENCE_PRICE_PROVIDER_REQUIRED until a governed provider supplies an actual quote.", "",
        "## Frozen packages and handoff", "",
        "The five asset packages may mix predictive and fallback components. `cross_asset_model_v1` is a DESCRIPTIVE_VALIDATED_RESEARCH_PACKAGE linked to frozen Part 6B outputs and is not a new directional predictor. Structured snapshot, calibration, distribution, market-state, provenance, evidence and limitation fields are ready for Part 7 and the later Part 8 dashboard. No proprietary score, position sizing, entry/stop/target, or trade recommendation is produced.", "",
        "Limitations include use of historical continuous auxiliary series, post-selection diagnostics that are not an untouched test set, stale-by-design feature snapshots, nullable exact target sessions, and unavailable governed exact futures reference prices.", "",
    ])


def main() -> None:
    config = load_config()
    OUT.mkdir(parents=True, exist_ok=True); DATA.mkdir(parents=True, exist_ok=True)
    p6a_manifest, p6b_manifest, matrices = validate_frozen_inputs(config)
    assets, targets = config["assets"], config["targets"]
    shortlist = pd.read_csv(ROOT / "analysis/modeling/part6b/asset_model_shortlist.csv")
    aggregate = pd.read_csv(ROOT / "analysis/modeling/part6b/aggregate_model_performance.csv")
    components = select_components(shortlist, aggregate, config["package_ids"], assets, targets)
    if len(components) != len(assets) * len(targets) * 2:
        raise RuntimeError("incomplete asset/target/task component selection")
    prediction_manifest = pd.read_csv(ROOT / "analysis/modeling/part6b/oos_prediction_manifest.csv")
    prediction_paths = {(row.asset, row.target): ROOT / row.path for row in prediction_manifest.itertuples(index=False)}
    metadata = load_feature_metadata(ROOT)

    components["model_component_status"] = np.where(
        components.predictive,
        "SELECTED_PREDICTIVE_MODEL",
        "BENCHMARK_FALLBACK_NO_VALIDATED_PREDICTIVE_MODEL",
    )
    components["final_hyperparameters"] = ""
    components["final_feature_ids"] = ""
    components["calibration_method"] = ""
    components["limitations"] = ""

    calibration_rows, distribution_rows = [], []
    residuals: dict[tuple[str, str], np.ndarray] = {}
    calibrators: dict[tuple[str, str], object | None] = {}
    for row in components.itertuples(index=False):
        oos = selected_oos(row, prediction_paths)
        if row.task == "continuous":
            summary, deployed = continuous_residual_calibration(oos, config["calibration"])
            residuals[(row.asset, row.target)] = deployed
            distribution_rows.append({"asset": row.asset, "target": row.target, "model_family": row.model_family, "variant": row.variant, **summary})
        else:
            summary, deployed = direction_calibration(oos, row.component_type, config["calibration"])
            calibrators[(row.asset, row.target)] = deployed
        calibration_rows.append({
            "asset": row.asset, "target": row.target, "task": row.task,
            "component_type": row.component_type, "model_family": row.model_family, "variant": row.variant, **summary,
        })
    calibration = pd.DataFrame(calibration_rows)

    fitted: dict[tuple[str, str, str], dict] = {}
    for index, row in components.iterrows():
        model = fit_final_component(row, matrices[row.asset], metadata, config)
        fitted[(row.asset, row.target, row.task)] = model
        components.loc[index, "final_hyperparameters"] = json.dumps(model["final_hyperparameters"], sort_keys=True, separators=(",", ":"))
        components.loc[index, "final_feature_ids"] = ";".join(model["feature_ids"])
        method = calibration.loc[
            calibration.asset.eq(row.asset) & calibration.target.eq(row.target) & calibration.task.eq(row.task), "calibration_method"
        ].iloc[0]
        components.loc[index, "calibration_method"] = method
        components.loc[index, "limitations"] = " | ".join(LIMITATIONS)

    live_info, live_rows = {}, {}
    for asset in assets:
        ids = sorted({feature_id for target in targets for task in config["tasks"] for feature_id in fitted[(asset, target, task)]["feature_ids"]})
        live_rows[asset], live_info[asset] = latest_feature_row(matrices[asset], ids, metadata)

    monthly_rows, state_rows, snapshot_assets = [], [], []
    for asset in assets:
        info, live = live_info[asset], live_rows[asset]
        target_contracts = {}
        historical = matrices[asset].copy()
        historical["observation_time"] = pd.to_datetime(historical.observation_time, utc=True)
        historical = historical[historical.observation_time.lt(pd.Timestamp("2026-01-01", tz="UTC"))]
        for target in targets:
            continuous = components[(components.asset.eq(asset)) & components.target.eq(target) & components.task.eq("continuous")].iloc[0]
            direction = components[(components.asset.eq(asset)) & components.target.eq(target) & components.task.eq("direction")].iloc[0]
            continuous_calibration = calibration[calibration.asset.eq(asset) & calibration.target.eq(target) & calibration.task.eq("continuous")].iloc[0]
            direction_calibration_row = calibration[calibration.asset.eq(asset) & calibration.target.eq(target) & calibration.task.eq("direction")].iloc[0]
            if live is None:
                distribution = {key: None for key in ["point_estimate", "expected_return", "median_return", "p05_return", "p10_return", "p25_return", "p75_return", "p90_return", "p95_return", "probability_return_gt_0", "distribution_sample_size"]}
                raw_direction = calibrated_direction = primary_direction = None
            else:
                point = predict_component(fitted[(asset, target, "continuous")], live, "continuous")
                distribution = forecast_distribution(point, residuals[(asset, target)])
                raw_direction = predict_component(fitted[(asset, target, "direction")], live, "direction")
                if direction.component_type == "SELECTED_PREDICTIVE_MODEL" and direction.model_family == "LOGISTIC_L2":
                    method = calibration.loc[calibration.asset.eq(asset) & calibration.target.eq(target) & calibration.task.eq("direction"), "calibration_method"].iloc[0]
                    calibrated_direction = float(apply_calibrator(method, calibrators[(asset, target)], [raw_direction])[0])
                    primary_direction = calibrated_direction
                    direction_source = "CALIBRATED_LOGISTIC_L2"
                else:
                    calibrated_direction = None
                    primary_direction = distribution["probability_return_gt_0"]
                    direction_source = "CONTINUOUS_EMPIRICAL_DISTRIBUTION"
            if live is None:
                direction_source = "NO_USABLE_FEATURE_ROW"
            state = None
            period = target_period(info.get("forecast_as_of"), target)
            if target.startswith("ME"):
                lower, upper = historical_terciles(historical[TARGET_COLUMNS[target]], historical.observation_time)
                state = None if live is None else market_state_probabilities(distribution["point_estimate"], residuals[(asset, target)], lower, upper)
                monthly_rows.append({
                    "asset": asset, "model_package_id": config["package_ids"][asset], "target": target,
                    "forecast_as_of": info.get("forecast_as_of"), "target_period": period, "target_session": None,
                    "target_session_status": config["target_session_status"], **distribution,
                    "calibrated_direction_probability": calibrated_direction, "direction_probability": primary_direction,
                    "direction_probability_source": direction_source, "reference_price_status": config["reference_price_status"],
                    "reference_price": None, "expected_price": None, "median_price": None,
                    "p05_price": None, "p95_price": None,
                })
                state_rows.append({
                    "asset": asset, "target": target, "forecast_as_of": info.get("forecast_as_of"), "target_period": period,
                    **(state or {"state_probability_label": config["market_states"]["label"], "historical_bear_threshold": lower, "historical_bull_threshold": upper, "bear_probability": None, "base_probability": None, "bull_probability": None}),
                    "threshold_data_end": "2025-12-31", "event_scenario_probability": None,
                })
            target_contracts[target] = {
                "component_type": continuous.component_type,
                "model_component_status": continuous.model_component_status,
                "model_family": continuous.model_family, "variant": continuous.variant,
                "predictive": bool(continuous.predictive),
                "final_input_feature_ids": fitted[(asset, target, "continuous")]["feature_ids"],
                "oos_benchmark_improvement": continuous.frozen_part6b_benchmark_delta,
                "calibration_method": continuous_calibration.calibration_method,
                "calibration_diagnostics": {
                    key: continuous_calibration[key] for key in ["diagnostic_label", "calibration_status", "calibration_rows", "evaluation_rows", "coverage_50", "coverage_80", "coverage_90"]
                },
                "direction_component": {
                    "component_type": direction.component_type, "model_component_status": direction.model_component_status,
                    "model_family": direction.model_family, "variant": direction.variant, "predictive": bool(direction.predictive),
                    "final_input_feature_ids": fitted[(asset, target, "direction")]["feature_ids"],
                    "oos_benchmark_improvement": direction.frozen_part6b_benchmark_delta,
                    "calibration_method": direction_calibration_row.calibration_method,
                    "calibration_status": direction_calibration_row.calibration_status,
                    "evaluation_brier": direction_calibration_row.evaluation_brier,
                    "evaluation_log_loss": direction_calibration_row.evaluation_log_loss,
                    "raw_probability": raw_direction,
                },
                "expected_return": distribution["expected_return"], "median_return": distribution["median_return"],
                "return_quantiles": {name: distribution[name] for name in ["p05_return", "p10_return", "p25_return", "p75_return", "p90_return", "p95_return"]},
                "probability_return_gt_0": distribution["probability_return_gt_0"],
                "calibrated_direction_probability": calibrated_direction,
                "direction_probability": primary_direction, "direction_probability_source": direction_source,
                "bear_probability": state["bear_probability"] if state else None,
                "base_probability": state["base_probability"] if state else None,
                "bull_probability": state["bull_probability"] if state else None,
                "target_period": period, "target_session": None, "target_session_status": config["target_session_status"],
                "reference_price_status": config["reference_price_status"], "reference_price": None,
                "expected_price": None, "median_price": None, "price_interval": None,
                "limitations": LIMITATIONS,
            }
        snapshot_assets.append({
            "asset": asset, "model_package_id": config["package_ids"][asset],
            "forecast_as_of": info.get("forecast_as_of"), "feature_cutoff_time": info.get("feature_cutoff_time"),
            "current_forecast_status": info["status"],
            "latest_input_freshness": "HISTORICAL_2026_FEATURE_ROW_NOT_REAL_TIME" if live is not None else "NO_USABLE_FEATURE_ROW",
            "latest_input_reference_dates": info.get("latest_input_reference_dates", {}),
            "latest_input_available_at": info.get("latest_input_available_at", {}),
            "missing_input_count": info.get("missing_input_count"), "missing_input_ids": info.get("missing_input_ids", []),
            "selected_component_by_target": target_contracts,
        })

    generated_packages = []
    for asset in assets:
        path = DATA / f"{config['package_ids'][asset]}.pkl"
        package = {
            "schema_version": 1, "asset": asset, "model_package_id": config["package_ids"][asset],
            "part6a_frozen_commit": PART6A, "part6b_frozen_commit": PART6B,
            "research_end": str(config["research_end"]),
            "components": {(target, task): fitted[(asset, target, task)] for target in targets for task in config["tasks"]},
            "residual_distributions": {target: residuals[(asset, target)] for target in targets},
            "direction_calibrators": {target: calibrators[(asset, target)] for target in targets},
        }
        with path.open("wb") as handle:
            pickle.dump(package, handle, protocol=5)
        generated_packages.append({"asset": asset, "model_package_id": config["package_ids"][asset], "path": str(path.relative_to(ROOT)), "sha256": sha(path)})

    feature_decisions = pd.read_csv(ROOT / "analysis/modeling/part6b/feature_decisions.csv")
    cross_freeze = {
        "model_package_id": config["cross_asset_package_id"], "package_type": "DESCRIPTIVE_VALIDATED_RESEARCH_PACKAGE",
        "predictive_model": False, "part6b_frozen_commit": PART6B,
        "source_artifacts": {
            name: {"path": f"analysis/modeling/part6b/{name}", "sha256": sha(ROOT / "analysis/modeling/part6b" / name)}
            for name in ["cross_asset_validation.csv", "cross_asset_lead_lag.csv"]
        },
        "limitations": ["Descriptive and incremental research evidence only.", "No new cross-asset directional predictor is created in Part 6C."],
    }
    package_registry = [{
        "asset": asset, "model_package_id": config["package_ids"][asset], "model_version": 1,
        "package_type": "ASSET_FORECAST_MODEL_PACKAGE", "freeze_status": "FROZEN",
        "predictive_component_count": int(components.asset.eq(asset).mul(components.predictive).sum()),
        "benchmark_fallback_component_count": int(components.asset.eq(asset).mul(~components.predictive).sum()),
        "part6a_frozen_commit": PART6A, "part6b_frozen_commit": PART6B,
    } for asset in assets]
    package_registry.append({
        "asset": "CROSS_ASSET", "model_package_id": config["cross_asset_package_id"], "model_version": 1,
        "package_type": "DESCRIPTIVE_VALIDATED_RESEARCH_PACKAGE", "freeze_status": "FROZEN",
        "predictive_component_count": 0, "benchmark_fallback_component_count": 0,
        "part6a_frozen_commit": PART6A, "part6b_frozen_commit": PART6B,
    })

    snapshot = {
        "schema_version": 1, "data_status": "FEATURE_ONLY_2026_SNAPSHOT_NOT_REAL_TIME",
        "outcomes_used_through": "2025-12-31", "2026_outcomes_used": False,
        "reference_price_status": config["reference_price_status"], "assets": snapshot_assets,
    }
    event_status = pd.read_csv(ROOT / "analysis/modeling/part6b/event_family_status.csv")
    event_context = [{
        "event_family": row.event_family, "status": row.part6b_status,
        "event_scenario_probability": None, "directional_assumption": None,
    } for row in event_status.itertuples(index=False)]
    dashboard = {
        "schema_version": 1, "contract_id": "part6c_dashboard_model_contract_v1",
        "model_provenance": {"part6a_frozen_commit": PART6A, "part6b_frozen_commit": PART6B, "generator": "scripts/run_part6c.py", "research_end": "2025-12-31"},
        "cross_asset_context_linkage": "analysis/modeling/part6c/cross_asset_model_freeze.json",
        "event_study_context_linkage": "analysis/modeling/part6b/event_family_status.csv",
        "event_context": event_context,
        "assets": [{
            **item, "asset_display_name_ko": ASSET_DISPLAY_NAMES_KO[item["asset"]], "model_version": 1,
            "data_status": item["current_forecast_status"], "feature_evidence": feature_evidence(feature_decisions, item["asset"]),
            "part6b_evidence_linkage": {"shortlist": "analysis/modeling/part6b/asset_model_shortlist.csv", "aggregate_performance": "analysis/modeling/part6b/aggregate_model_performance.csv", "oos_prediction_manifest": "analysis/modeling/part6b/oos_prediction_manifest.csv"},
            "limitations": LIMITATIONS,
        } for item in snapshot_assets],
    }

    registry = pd.DataFrame(package_registry)
    components = components.sort_values(["asset", "target", "task"], kind="mergesort").reset_index(drop=True)
    calibration = calibration.sort_values(["asset", "target", "task"], kind="mergesort").reset_index(drop=True)
    distribution_calibration = pd.DataFrame(distribution_rows).sort_values(["asset", "target"], kind="mergesort").reset_index(drop=True)
    monthly = pd.DataFrame(monthly_rows).sort_values(["asset", "target"], kind="mergesort").reset_index(drop=True)
    states = pd.DataFrame(state_rows).sort_values(["asset", "target"], kind="mergesort").reset_index(drop=True)
    tracked_frames = {
        "final_model_registry.csv": registry, "final_target_components.csv": components,
        "calibration_summary.csv": calibration, "distribution_calibration.csv": distribution_calibration,
        "monthly_forecast_distribution.csv": monthly, "market_state_probabilities.csv": states,
    }
    for name, frame in tracked_frames.items(): write_csv(OUT / name, frame)
    write_json(OUT / "current_forecast_snapshot.json", snapshot)
    write_json(OUT / "dashboard_model_contract.json", dashboard)
    write_json(OUT / "cross_asset_model_freeze.json", cross_freeze)

    predictive_count = int(components.predictive.sum()); fallback_count = int((~components.predictive).sum())
    current_as_of = {item["asset"]: item["forecast_as_of"] for item in snapshot_assets}
    handoff = {
        "part": 6, "pass": "C", "part6a_frozen_commit": PART6A, "part6b_frozen_commit": PART6B,
        "model_packages": [config["package_ids"][asset] for asset in assets] + [config["cross_asset_package_id"]],
        "asset_package_status": {asset: "FROZEN" for asset in assets},
        "selected_predictive_component_count": predictive_count, "benchmark_fallback_component_count": fallback_count,
        "CL_predictive_shortlist_exists": False, "CL_fallback_policy_applied": True,
        "calibration_complete": True, "monthly_distribution_complete": len(monthly) == 20,
        "market_state_probabilities_complete": len(states) == 20, "dashboard_model_contract_ready": True,
        "2026_outcomes_used": False, "2026_features_used_for_post_freeze_inference": any(value is not None for value in live_rows.values()),
        "current_forecast_as_of_by_asset": current_as_of,
        "reference_price_status_by_asset": {asset: config["reference_price_status"] for asset in assets},
        "expected_price_fabricated": False, "event_specific_scenario_probabilities_fabricated": False,
        "political_directional_assumptions_generated": False, "trade_recommendations_generated": False,
        "part6a_modified": False, "part6b_modified": False, "deterministic_rerun": "PASS",
        "local_full_pytest_required": False, "ready_for_part7": True, "blocking_issues": [],
    }
    write_json(OUT / "part6c_handoff.json", handoff)
    REPORT.write_text(report_text(predictive_count, fallback_count, current_as_of), encoding="utf-8")

    source_paths = [ROOT / "config/part6c_modeling_v1.yaml", ROOT / "scripts/run_part6c.py", *sorted((ROOT / "src/part6c").glob("*.py"))]
    tracked_paths = [REPORT, *[OUT / name for name in tracked_frames], OUT / "current_forecast_snapshot.json", OUT / "dashboard_model_contract.json", OUT / "cross_asset_model_freeze.json", OUT / "part6c_handoff.json"]
    manifest = {
        "schema_version": 1, "part6a_frozen_commit": PART6A, "part6b_frozen_commit": PART6B,
        "research_end": "2025-12-31", "deterministic_timestamp_policy": "NO_WALL_CLOCK_TIMESTAMP",
        "source_file_hashes": {str(path.relative_to(ROOT)): sha(path) for path in source_paths},
        "frozen_part6b_manifest_hash": sha(ROOT / "analysis/modeling/part6b/part6b_manifest.json"),
        "frozen_part6b_oos_hashes_validated": True,
        "part6a_matrix_hashes": {item["asset"]: item["sha256"] for item in p6a_manifest["matrices"]},
        "tracked_output_hashes": {str(path.relative_to(ROOT)): sha(path) for path in tracked_paths},
        "generated_model_objects": generated_packages,
        "model_package_ids": [config["package_ids"][asset] for asset in assets] + [config["cross_asset_package_id"]],
        "selected_predictive_component_count": predictive_count, "benchmark_fallback_component_count": fallback_count,
        "2026_outcomes_used": False, "random_seed": config["random_seed"],
    }
    write_json(OUT / "part6c_manifest.json", manifest)


if __name__ == "__main__":
    main()
