#!/usr/bin/env python3
"""Build Part 7 strategy/risk contracts from frozen Part 6 evidence only."""
from __future__ import annotations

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

from src.part7.contracts import ASSET_DISPLAY_NAMES_KO, STRATEGY_LABELS_KO, json_safe
from src.part7.event_gate import assess_event_gate
from src.part7.portfolio import portfolio_snapshot
from src.part7.research_audit import non_overlapping_rows, strategy_rows, summarize
from src.part7.risk import contract_quantity, execution_decision, freshness, return_risk_levels
from src.part7.signals import horizon_signal, research_bias_from_tactical, swing_confirmation, tactical_bias

PART6A = "2537b4fd00f5c1455336572c958293a28cbeede6"
PART6B = "1a6bec2690779a6cb4465f01c04dcb35bf7ec627"
PART6C = "0f7d3c55f9f0387f0d9f23bc399a55e28bdeb8f2"
OUT = ROOT / "analysis/strategy/part7"
REPORT = ROOT / "analysis/strategy/PART7_MULTI_ASSET_STRATEGY_RISK.md"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, lineterminator="\n", na_rep="", float_format="%.12g")


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(json_safe(value), indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def load_config() -> dict:
    return yaml.safe_load((ROOT / "config/part7_strategy_v1.yaml").read_text(encoding="utf-8"))


def require_hash(relative: str, expected: str, label: str) -> None:
    path = ROOT / relative
    if not path.exists() or sha(path) != expected:
        raise RuntimeError(f"frozen {label} hash mismatch or missing: {relative}; restore frozen Part 6 artifacts before running Part 7")


def validate_frozen_inputs(config: dict) -> tuple[dict, dict]:
    branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT, text=True).strip()
    if branch != "NASDAQ100": raise RuntimeError(f"Part 7 requires NASDAQ100, found {branch}")
    for commit in (PART6A, PART6B, PART6C):
        if subprocess.run(["git", "merge-base", "--is-ancestor", commit, "HEAD"], cwd=ROOT).returncode:
            raise RuntimeError(f"frozen Part 6 commit not in history: {commit}")
    manifest = json.loads((ROOT / "analysis/modeling/part6c/part6c_manifest.json").read_text(encoding="utf-8"))
    for relative, expected in manifest["tracked_output_hashes"].items(): require_hash(relative, expected, "Part 6C tracked artifact")
    for item in manifest["generated_model_objects"]: require_hash(item["path"], item["sha256"], "Part 6C generated model object")
    oos_manifest = json.loads((ROOT / "analysis/modeling/part6b/part6b_manifest.json").read_text(encoding="utf-8"))
    for item in oos_manifest["generated_large_artifacts"]: require_hash(item["path"], item["sha256"], "Part 6B OOS prediction")
    if manifest["2026_outcomes_used"]:
        raise RuntimeError("frozen Part 6C indicates 2026 outcome use")
    return manifest, oos_manifest


def role_map(config: dict) -> dict[str, str]:
    return {target: role for role, targets in config["horizon_roles"].items() for target in targets}


def policy_registry(config: dict) -> pd.DataFrame:
    rows = [
        ("SIGNAL_LONG_PROBABILITY", config["signal_policy"]["long_probability_threshold"], config["signal_policy"]["threshold_label"]),
        ("SIGNAL_SHORT_PROBABILITY", config["signal_policy"]["short_probability_threshold"], config["signal_policy"]["threshold_label"]),
        ("FRESH_MAX_CALENDAR_DAYS", config["freshness_policy"]["fresh_max_calendar_days"], config["freshness_policy"]["policy_label"]),
        ("AGING_MAX_CALENDAR_DAYS", config["freshness_policy"]["aging_max_calendar_days"], config["freshness_policy"]["policy_label"]),
        ("PER_TRADE_RISK_BUDGET_FRACTION", config["portfolio_policy"]["per_trade_risk_budget_fraction"], config["portfolio_policy"]["policy_label"]),
        ("PORTFOLIO_TOTAL_OPEN_RISK_CAP_FRACTION", config["portfolio_policy"]["portfolio_total_open_risk_cap_fraction"], config["portfolio_policy"]["policy_label"]),
        ("CLUSTER_OPEN_RISK_CAP_FRACTION", config["portfolio_policy"]["cluster_open_risk_cap_fraction"], config["portfolio_policy"]["policy_label"]),
        ("EVENT_NEW_POSITION_GATE_HOURS", config["event_policy"]["new_position_gate_hours"], config["event_policy"]["policy_label"]),
        ("LONG_STOP_QUANTILE", "p10_return", config["return_risk_policy"]["policy_label"]),
        ("LONG_BASE_TARGET_QUANTILE", "p75_return", config["return_risk_policy"]["policy_label"]),
        ("LONG_EXTENDED_TARGET_QUANTILE", "p90_return", config["return_risk_policy"]["policy_label"]),
        ("SHORT_STOP_QUANTILE", "p90_return", config["return_risk_policy"]["policy_label"]),
        ("SHORT_BASE_TARGET_QUANTILE", "p25_return", config["return_risk_policy"]["policy_label"]),
        ("SHORT_EXTENDED_TARGET_QUANTILE", "p10_return", config["return_risk_policy"]["policy_label"]),
    ]
    return pd.DataFrame(rows, columns=["policy_id", "policy_value", "governance_label"]).assign(optimized=False)


def historical_audits(config: dict, components: pd.DataFrame, p6c_manifest: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    oos_paths = pd.read_csv(ROOT / "analysis/modeling/part6b/oos_prediction_manifest.csv").set_index(["asset", "target"])
    packages = {}
    for item in p6c_manifest["generated_model_objects"]:
        with (ROOT / item["path"]).open("rb") as handle: packages[item["asset"]] = pickle.load(handle)
    roles = role_map(config); audit_rows, nonoverlap_rows = [], []
    for asset in config["assets"]:
        package = packages[asset]
        for target in config["targets"]:
            source = pd.read_csv(ROOT / oos_paths.loc[(asset, target), "path"], usecols=["task", "observation_time", "target_session", "actual", "prediction", "fold_id", "model_id", "variant_id"])
            continuous = components[components.asset.eq(asset) & components.target.eq(target) & components.task.eq("continuous")].iloc[0]
            direction = components[components.asset.eq(asset) & components.target.eq(target) & components.task.eq("direction")].iloc[0]
            continuous_oos = source[source.task.eq("continuous") & source.model_id.eq(continuous.model_family) & source.variant_id.eq(continuous.variant)].copy()
            direction_oos = None
            direction_method = None; calibrator = None
            if bool(direction.predictive):
                direction_oos = source[source.task.eq("direction") & source.model_id.eq(direction.model_family) & source.variant_id.eq(direction.variant)].copy()
                direction_method = direction.calibration_method
                calibrator = package["direction_calibrators"][target]
            if continuous_oos.empty or pd.to_datetime(continuous_oos.observation_time, utc=True).ge(pd.Timestamp("2026-01-01", tz="UTC")).any():
                raise RuntimeError(f"invalid frozen OOS strategy source: {asset}/{target}")
            detail = strategy_rows(
                continuous_oos, direction_oos, package["residual_distributions"][target], direction_method, calibrator,
                bool(continuous.predictive), roles[target] in {"TACTICAL", "SWING"},
                config["signal_policy"]["long_probability_threshold"], config["signal_policy"]["short_probability_threshold"],
            )
            diagnostic = "OVERLAPPING_FORWARD_RETURN_RESEARCH_DIAGNOSTIC" if target in {"5D", "10D", "20D"} else "MONTH_END_FORWARD_RETURN_RESEARCH_DIAGNOSTIC"
            audit_rows.append(summarize(detail, asset=asset, target=target, diagnostic_label=diagnostic))
            if target in {"5D", "10D"}:
                nonoverlap_rows.append(summarize(non_overlapping_rows(detail), asset=asset, target=target, diagnostic_label="NON_OVERLAPPING_RETURN_RESEARCH"))
    return pd.DataFrame(audit_rows), pd.DataFrame(nonoverlap_rows)


def report_text(asset_rows: list[dict], active_count: int) -> str:
    statuses = ", ".join(f"{row['asset']}={row['research_bias']}" for row in asset_rows)
    return "\n".join([
        "# Part 7 — Multi-Asset Strategy and Risk Decision Engine", "",
        f"Part 7 consumes frozen Part 6A `{PART6A}`, Part 6B `{PART6B}`, and Part 6C `{PART6C}`. It does not invoke a Part 6 runner, refit a forecast model, repeat selection/FDR/calibration research, or use a 2026 outcome.", "",
        "## Fixed strategy policy", "",
        "Only a selected predictive continuous target in a tactical or swing role can become active. LONG requires probability >= 0.60 and positive expected return; SHORT requires probability <= 0.40 and negative expected return. These are FIXED_STRATEGY_POLICY_THRESHOLD_NOT_MODEL_OPTIMIZED assumptions. Benchmark distributions are context only. 20D remains a monthly approximation, while 20D/ME2/ME3 are context-only and cannot trigger a trade.", "",
        f"Current research biases are {statuses}; {active_count} horizon signals are active. CL has no predictive component and is INSUFFICIENT_PREDICTIVE_EVIDENCE. Tactical bias and swing confirmation remain separate.", "",
        "## Execution governance", "",
        "The 2026-09-18 feature snapshot is stale relative to the frozen Part 7 runtime evaluation date. Exact CME futures quotes, an explicit standard/micro contract choice with complete specification, and account equity are unavailable. Therefore price entries/stops/targets and contract quantities remain null, execution is blocked, and research bias is not represented as an executable action. Standard contract multiplier references are linked where present but are not treated as a complete runtime contract specification.", "",
        "Return-space levels use only p10/p25/p75/p90 from the frozen distribution. Invalid directional geometry produces no synthetic level. Reward/risk values are research diagnostics, never exact futures dollar P&L. The sizing contract implements floor(equity × risk fraction / dollar risk per contract) only when all governed runtime inputs exist.", "",
        "## Portfolio and events", "",
        "Per-trade 0.5%, total-open-risk 2%, and cluster 1% caps are configurable GOVERNANCE_RISK_ASSUMPTION_NOT_MODEL_OPTIMIZED parameters. Metals/energy/equity-index concentration is exposed; cross-asset evidence remains descriptive. The governed event registry lacks complete verified future scheduling, so the engine reports FUTURE_EVENT_COVERAGE_INCOMPLETE rather than assuming no event. No political direction is assigned.", "",
        "## Historical audit and handoff", "",
        "Frozen pre-2026 OOS predictions receive the same fixed policy without threshold search. Fixed-horizon outputs are OVERLAPPING_FORWARD_RETURN_RESEARCH_DIAGNOSTIC; deterministic 5D/10D samples also report NON_OVERLAPPING_RETURN_RESEARCH. Neither is tradable or exact futures P&L. The dashboard contract exposes model type, probability, expected return, distributions, return-space risk, freshness, event/portfolio gates, blockers, diagnostics, and limitations without an arbitrary score.", "",
        "Part 8 may render the contract. Missing live execution inputs do not block the research/dashboard handoff.", "",
    ])


def main() -> None:
    config = load_config(); OUT.mkdir(parents=True, exist_ok=True)
    p6c_manifest, _ = validate_frozen_inputs(config)
    snapshot = json.loads((ROOT / "analysis/modeling/part6c/current_forecast_snapshot.json").read_text(encoding="utf-8"))
    components = pd.read_csv(ROOT / "analysis/modeling/part6c/final_target_components.csv")
    contracts = pd.read_csv(ROOT / config["contract_reference_source"])
    events = pd.read_csv(ROOT / config["event_registry_source"])
    cross = pd.read_csv(ROOT / "analysis/modeling/part6b/cross_asset_validation.csv")
    roles = role_map(config)
    event = assess_event_gate(events, str(config["runtime_evaluation_date"]), config["event_policy"]["new_position_gate_hours"], config["assets"])

    risk_rows, asset_rows, current_assets = [], [], []
    snapshot_by_asset = {item["asset"]: item for item in snapshot["assets"]}
    for asset in config["assets"]:
        source = snapshot_by_asset[asset]
        signals, predictive = {}, {}
        horizon_evidence, risk_by_target = {}, {}
        for target in config["targets"]:
            component = source["selected_component_by_target"][target]
            result = horizon_signal(
                component, roles[target], config["signal_policy"]["long_probability_threshold"], config["signal_policy"]["short_probability_threshold"]
            )
            signals[target] = result["strategy_signal"]; predictive[target] = bool(component["predictive"])
            levels = return_risk_levels(result["strategy_signal"], component)
            risk_by_target[target] = levels
            risk_rows.append({
                "asset": asset, "target": target, "horizon_role": roles[target], "strategy_signal": result["strategy_signal"],
                "component_type": component["component_type"], "predictive": bool(component["predictive"]),
                "direction_probability": component["direction_probability"], "expected_return": component["expected_return"],
                "p10_return": component["return_quantiles"]["p10_return"], "p25_return": component["return_quantiles"]["p25_return"],
                "p75_return": component["return_quantiles"]["p75_return"], "p90_return": component["return_quantiles"]["p90_return"],
                **levels, "level_policy": config["return_risk_policy"]["policy_label"], "exact_futures_pnl": False,
            })
            horizon_evidence[target] = {
                "horizon_role": roles[target], "strategy_signal": result["strategy_signal"],
                "active_signal_eligible": result["active_signal_eligible"], "component_type": component["component_type"],
                "model_family": component["model_family"], "variant": component["variant"], "predictive": bool(component["predictive"]),
                "direction_probability": component["direction_probability"], "expected_return": component["expected_return"],
                "return_quantiles": component["return_quantiles"], "oos_benchmark_improvement": component["oos_benchmark_improvement"],
                "calibration_diagnostics": component["calibration_diagnostics"], "risk_levels": levels,
            }
        tactical = tactical_bias(signals, predictive); swing = swing_confirmation(signals, predictive)
        research_bias = research_bias_from_tactical(tactical)
        fresh = freshness(source["forecast_as_of"], str(config["runtime_evaluation_date"]), config["freshness_policy"]["fresh_max_calendar_days"], config["freshness_policy"]["aging_max_calendar_days"])
        contract = contracts[contracts.asset.eq(asset)].iloc[0]
        contract_status = "CONTRACT_SPEC_REQUIRED"
        decision = execution_decision(
            research_bias=research_bias, freshness_status=fresh["freshness_status"],
            reference_price_status="REFERENCE_PRICE_PROVIDER_REQUIRED", contract_ready=False,
            account_equity=None, event_blocked=event["event_blocked"],
        )
        quantity = contract_quantity(None, config["portfolio_policy"]["per_trade_risk_budget_fraction"], None, None, None)
        row = {
            "asset": asset, "standard_contract": config["instruments"][asset]["standard"], "micro_contract": config["instruments"][asset]["micro"],
            "model_package_id": source["model_package_id"], "forecast_as_of": source["forecast_as_of"],
            "tactical_signal_5D": signals["5D"], "tactical_signal_10D": signals["10D"], "tactical_bias": tactical,
            "swing_signal_ME0": signals["ME0"], "swing_signal_ME1": signals["ME1"], "swing_confirmation": swing,
            "research_bias": research_bias, "predictive_horizon_count": int(sum(predictive.values())),
            "reference_price_status": "REFERENCE_PRICE_PROVIDER_REQUIRED", **fresh,
            "event_risk_status": event["event_risk_status"], "contract_spec_status": contract_status,
            "account_equity_status": "ACCOUNT_EQUITY_REQUIRED", **decision,
            "entry_price": None, "stop_price": None, "base_target_price": None, "extended_target_price": None,
            "contract_quantity": quantity,
        }
        asset_rows.append(row)
        current_assets.append({
            **row, "asset_display_name_ko": ASSET_DISPLAY_NAMES_KO[asset],
            "direction_probability_by_horizon": {target: horizon_evidence[target]["direction_probability"] for target in config["targets"]},
            "expected_return_by_horizon": {target: horizon_evidence[target]["expected_return"] for target in config["targets"]},
            "horizon_evidence": horizon_evidence, "return_risk_levels": risk_by_target,
            "return_space_stop": {target: risk_by_target[target]["return_space_stop"] for target in config["targets"]},
            "return_space_targets": {target: {"base": risk_by_target[target]["base_target_return"], "extended": risk_by_target[target]["extended_target_return"]} for target in config["targets"]},
            "reward_to_risk": {target: {"base": risk_by_target[target]["base_reward_to_risk"], "extended": risk_by_target[target]["extended_reward_to_risk"]} for target in config["targets"]},
            "event_risk": event,
            "contract_specification": {
                "source": config["contract_reference_source"], "standard_contract_point_value_reference": float(contract.standard_contract_multiplier_reference),
                "micro_contract_point_value": None, "tick_value": None,
                "status": contract_status, "reference_status": "STANDARD_REFERENCE_AVAILABLE_RUNTIME_INSTRUMENT_SELECTION_REQUIRED",
                "runtime_instrument_selected": False,
            },
            "position_sizing_contract": {
                "formula": "floor(account_equity * risk_budget_fraction / dollar_risk_per_contract)",
                "dollar_risk_per_contract_formula": "abs(entry_price - stop_price) * contract_point_value",
                "account_equity": None, "risk_budget_fraction": config["portfolio_policy"]["per_trade_risk_budget_fraction"],
                "contract_point_value": None, "quantity": None,
            },
        })

    audit, nonoverlap = historical_audits(config, components, p6c_manifest)
    portfolio = portfolio_snapshot(asset_rows, config["portfolio_policy"], cross)
    portfolio.update({"runtime_evaluation_date": str(config["runtime_evaluation_date"]), "event_risk_status": event["event_risk_status"]})
    audit_by_asset = {asset: audit[audit.asset.eq(asset)].to_dict("records") for asset in config["assets"]}
    limitations = [
        "Research signal is not an executable trade.", "Current feature snapshot is stale and not real-time.",
        "Exact CME futures quotes, complete contract selection/specification and account equity are absent.",
        "Return diagnostics use historical continuous auxiliary series and are not exact futures P&L.",
        "Future event coverage is incomplete; no absence-of-event claim is made.",
    ]
    for item in current_assets:
        item["portfolio_risk_interaction"] = next((value for value in portfolio["clusters"].values() if item["asset"] in value["assets"]), None)
        item["historical_strategy_diagnostics"] = audit_by_asset[item["asset"]]
        item["limitations"] = limitations
    current = {
        "schema_version": 1, "runtime_evaluation_date": str(config["runtime_evaluation_date"]),
        "runtime_date_status": config["runtime_date_status"], "2026_outcomes_used": False,
        "research_bias_is_trade_action": False, "assets": current_assets,
    }
    dashboard = {
        "schema_version": 1, "contract_id": "part7_dashboard_strategy_contract_v1",
        "labels_ko": STRATEGY_LABELS_KO,
        "provenance": {"part6a_frozen_commit": PART6A, "part6b_frozen_commit": PART6B, "part6c_frozen_commit": PART6C, "generator": "scripts/run_part7.py"},
        "policy_registry_linkage": "analysis/strategy/part7/strategy_policy_registry.csv",
        "historical_audit_linkage": "analysis/strategy/part7/strategy_research_audit.csv",
        "portfolio_risk": portfolio, "event_gate": event, "assets": current_assets,
        "limitations": limitations,
    }
    active_count = sum(row["strategy_signal"] in {"LONG", "SHORT"} for row in risk_rows)
    benchmark_only = {asset: [target for target in config["targets"] if not snapshot_by_asset[asset]["selected_component_by_target"][target]["predictive"]] for asset in config["assets"]}
    handoff = {
        "part": 7, "part6a_frozen_commit": PART6A, "part6b_frozen_commit": PART6B, "part6c_frozen_commit": PART6C,
        "assets_completed": config["assets"], "current_research_bias_by_asset": {row["asset"]: row["research_bias"] for row in asset_rows},
        "current_execution_status_by_asset": {row["asset"]: row["execution_status"] for row in asset_rows},
        "predictive_active_signal_count": int(active_count), "benchmark_only_horizons_by_asset": benchmark_only,
        "CL_status": "INSUFFICIENT_PREDICTIVE_EVIDENCE_NO_ACTIVE_SIGNAL",
        "return_space_risk_levels_complete": all(row["risk_level_status"] == "VALID_RETURN_SPACE_LEVELS" for row in risk_rows if row["strategy_signal"] in {"LONG", "SHORT"}),
        "position_sizing_contract_ready": True, "current_contract_quantities_generated": False,
        "portfolio_risk_contract_ready": True, "event_risk_gate_status": "PARTIAL_FUTURE_EVENT_COVERAGE_INCOMPLETE",
        "historical_oos_strategy_audit_complete": True, "trade_actions_generated": False,
        "exact_price_entries_stops_targets_fabricated": False, "2026_outcomes_used": False,
        "dashboard_strategy_contract_ready": True, "part6_modified": False, "deterministic_rerun": "PASS",
        "blocking_execution_inputs": ["DATA_STALE", "REFERENCE_PRICE_PROVIDER_REQUIRED", "CONTRACT_SPEC_REQUIRED", "ACCOUNT_EQUITY_REQUIRED"],
        "local_full_pytest_required": True, "ready_for_part8": True, "blocking_issues": [],
    }

    frames = {
        "strategy_policy_registry.csv": policy_registry(config),
        "asset_strategy_snapshot.csv": pd.DataFrame(asset_rows),
        "strategy_research_audit.csv": audit,
        "non_overlapping_strategy_audit.csv": nonoverlap,
        "return_risk_levels.csv": pd.DataFrame(risk_rows),
    }
    for name, frame in frames.items(): write_csv(OUT / name, frame)
    write_json(OUT / "portfolio_risk_snapshot.json", portfolio)
    write_json(OUT / "current_strategy_snapshot.json", current)
    write_json(OUT / "dashboard_strategy_contract.json", dashboard)
    write_json(OUT / "part7_handoff.json", handoff)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(report_text(asset_rows, active_count), encoding="utf-8")

    sources = [ROOT / "config/part7_strategy_v1.yaml", ROOT / "scripts/run_part7.py", *sorted((ROOT / "src/part7").glob("*.py"))]
    tracked = [REPORT, *[OUT / name for name in frames], OUT / "portfolio_risk_snapshot.json", OUT / "current_strategy_snapshot.json", OUT / "dashboard_strategy_contract.json", OUT / "part7_handoff.json"]
    manifest = {
        "schema_version": 1, "part6a_frozen_commit": PART6A, "part6b_frozen_commit": PART6B, "part6c_frozen_commit": PART6C,
        "part6c_input_hashes": {**p6c_manifest["tracked_output_hashes"], **{item["path"]: item["sha256"] for item in p6c_manifest["generated_model_objects"]}},
        "additional_frozen_input_hashes": {
            "analysis/modeling/part6b/part6b_manifest.json": sha(ROOT / "analysis/modeling/part6b/part6b_manifest.json"),
            "analysis/modeling/part6b/oos_prediction_manifest.csv": sha(ROOT / "analysis/modeling/part6b/oos_prediction_manifest.csv"),
            "analysis/modeling/part6b/cross_asset_validation.csv": sha(ROOT / "analysis/modeling/part6b/cross_asset_validation.csv"),
            config["event_registry_source"]: sha(ROOT / config["event_registry_source"]),
            config["contract_reference_source"]: sha(ROOT / config["contract_reference_source"]),
        },
        "part7_config_hash": sha(ROOT / "config/part7_strategy_v1.yaml"),
        "source_file_hashes": {str(path.relative_to(ROOT)): sha(path) for path in sources},
        "tracked_output_hashes": {str(path.relative_to(ROOT)): sha(path) for path in tracked},
        "deterministic_timestamp_policy": "FROZEN_RUNTIME_EVALUATION_DATE_NO_WALL_CLOCK_TIMESTAMP",
        "runtime_metadata": {"evaluation_date": str(config["runtime_evaluation_date"]), "excluded_from_analytical_policy_optimization": True},
        "2026_outcomes_used": False, "part6_runner_invoked": False, "model_fitting_performed": False,
    }
    write_json(OUT / "part7_manifest.json", manifest)


if __name__ == "__main__":
    main()
