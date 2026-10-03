from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd
import pytest
import yaml

from src.part7.event_gate import assess_event_gate
from src.part7.research_audit import non_overlapping_rows
from src.part7.risk import contract_quantity, execution_decision, freshness, return_risk_levels
from src.part7.signals import horizon_signal, swing_confirmation, tactical_bias

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis/strategy/part7"
PART6A = "2537b4fd00f5c1455336572c958293a28cbeede6"
PART6B = "1a6bec2690779a6cb4465f01c04dcb35bf7ec627"
PART6C = "0f7d3c55f9f0387f0d9f23bc399a55e28bdeb8f2"
ASSETS = ["NQ", "GC", "SI", "CL", "NG"]


def sha(path: Path) -> str: return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def config(): return yaml.safe_load((ROOT / "config/part7_strategy_v1.yaml").read_text())


@pytest.fixture(scope="module")
def handoff(): return json.loads((OUT / "part7_handoff.json").read_text())


@pytest.fixture(scope="module")
def current(): return json.loads((OUT / "current_strategy_snapshot.json").read_text())


@pytest.fixture(scope="module")
def dashboard(): return json.loads((OUT / "dashboard_strategy_contract.json").read_text())


def test_part6_commits_and_tracked_paths_are_unchanged(config):
    assert [config["part6a_frozen_commit"], config["part6b_frozen_commit"], config["part6c_frozen_commit"]] == [PART6A, PART6B, PART6C]
    paths = ["analysis/modeling/part6a", "analysis/modeling/part6b", "analysis/modeling/part6c", "config/part6a_modeling_v1.yaml", "config/part6b_modeling_v1.yaml", "config/part6c_modeling_v1.yaml", "scripts/run_part6a.py", "scripts/run_part6b.py", "scripts/run_part6c.py", "src/part6a", "src/part6b", "src/part6c"]
    assert subprocess.run(["git", "diff", "--quiet", PART6C, "--", *paths], cwd=ROOT).returncode == 0


def test_all_frozen_part6c_hashes_match_and_were_recorded():
    frozen = json.loads((ROOT / "analysis/modeling/part6c/part6c_manifest.json").read_text())
    assert all(sha(ROOT / path) == expected for path, expected in frozen["tracked_output_hashes"].items())

    # Part 6C fitted model objects are research-regeneration artifacts under
    # git-ignored data/modeling/.  A fresh runtime/dashboard clone may
    # legitimately omit them.  If present they must match their frozen hash;
    # if absent they must be explicitly ignored rather than silently missing
    # from a supposedly tracked runtime contract.
    assert len(frozen["generated_model_objects"]) == 5
    for item in frozen["generated_model_objects"]:
        path = ROOT / item["path"]
        if path.exists():
            assert sha(path) == item["sha256"]
        else:
            relative = str(path.relative_to(ROOT))
            ignored = subprocess.run(
                ["git", "check-ignore", "-q", relative],
                cwd=ROOT,
            ).returncode == 0
            assert ignored, f"missing non-ignored Part 6C model object: {relative}"

    manifest = json.loads((OUT / "part7_manifest.json").read_text())
    assert len(manifest["part6c_input_hashes"]) == 16


def test_no_part6_runner_or_model_fit_reselection_invoked():
    source = (ROOT / "scripts/run_part7.py").read_text()
    assert "run_part6a" not in source and "run_part6b" not in source and "run_part6c" not in source
    assert "fit_final_component" not in source and "select_components" not in source and "tune_" not in source
    manifest = json.loads((OUT / "part7_manifest.json").read_text())
    assert manifest["part6_runner_invoked"] is False and manifest["model_fitting_performed"] is False


def test_signal_thresholds_fixed_not_optimized(config):
    assert config["signal_policy"]["long_probability_threshold"] == .60
    assert config["signal_policy"]["short_probability_threshold"] == .40
    assert config["signal_policy"]["threshold_label"] == "FIXED_STRATEGY_POLICY_THRESHOLD_NOT_MODEL_OPTIMIZED"
    registry = pd.read_csv(OUT / "strategy_policy_registry.csv")
    assert not registry.optimized.any()


def test_predictive_signal_rule_and_benchmark_cannot_trigger():
    long = {"predictive": True, "direction_probability": .60, "expected_return": .01, "component_type": "SELECTED_PREDICTIVE_MODEL"}
    short = {"predictive": True, "direction_probability": .40, "expected_return": -.01, "component_type": "SELECTED_PREDICTIVE_MODEL"}
    fallback = {**long, "predictive": False, "component_type": "BENCHMARK_FALLBACK"}
    assert horizon_signal(long, "TACTICAL")["strategy_signal"] == "LONG"
    assert horizon_signal(short, "SWING")["strategy_signal"] == "SHORT"
    assert horizon_signal(fallback, "TACTICAL")["strategy_signal"] == "FLAT"


def test_context_only_horizons_cannot_activate(config):
    component = {"predictive": True, "direction_probability": .99, "expected_return": .1, "component_type": "SELECTED_PREDICTIVE_MODEL"}
    assert set(config["horizon_roles"]["CONTEXT_ONLY"]) == {"20D", "ME2", "ME3"}
    assert horizon_signal(component, "CONTEXT_ONLY")["strategy_signal"] == "FLAT"


def test_tactical_and_swing_concepts_are_separate():
    signals = {"5D":"LONG", "10D":"SHORT", "ME0":"LONG", "ME1":"LONG"}
    predictive = {key: True for key in signals}
    assert tactical_bias(signals, predictive) == "MIXED"
    assert swing_confirmation(signals, predictive) == "CONFIRMS_LONG"


def test_cl_has_no_active_predictive_signal(current, handoff):
    cl = next(item for item in current["assets"] if item["asset"] == "CL")
    assert cl["research_bias"] == "INSUFFICIENT_PREDICTIVE_EVIDENCE"
    assert all(item["strategy_signal"] == "FLAT" for item in cl["horizon_evidence"].values())
    assert handoff["CL_status"] == "INSUFFICIENT_PREDICTIVE_EVIDENCE_NO_ACTIVE_SIGNAL"


def test_stale_snapshot_blocks_execution():
    value = freshness("2026-09-18T00:00:00+00:00", "2026-10-03")
    assert value == {"freshness_status":"STALE", "calendar_age_days":15}
    result = execution_decision(research_bias="LONG_BIAS", freshness_status="STALE", reference_price_status="OK", contract_ready=True, account_equity=100000, event_blocked=False)
    assert result["execution_status"] == "DATA_STALE" and result["trade_action"] is None


def test_missing_quote_contract_and_equity_block_execution(current):
    for item in current["assets"]:
        assert item["execution_status"] == "MULTIPLE_BLOCKERS" and item["trade_action"] is None
        assert {"DATA_STALE", "REFERENCE_PRICE_PROVIDER_REQUIRED", "CONTRACT_SPEC_REQUIRED", "ACCOUNT_EQUITY_REQUIRED"} <= set(item["blocker_reasons"])
        assert item["reference_price_status"] == "REFERENCE_PRICE_PROVIDER_REQUIRED"
        assert item["contract_spec_status"] == "CONTRACT_SPEC_REQUIRED"
        assert item["account_equity_status"] == "ACCOUNT_EQUITY_REQUIRED"


def test_no_proxy_quote_or_exact_price_fields(current):
    for item in current["assets"]:
        assert item["entry_price"] is item["stop_price"] is item["base_target_price"] is item["extended_target_price"] is None
        assert item["contract_quantity"] is None
    text = json.dumps(current).lower()
    assert "yahoo" not in text and "etf" not in text and "proxy_price" not in text


def test_position_sizing_contract_and_missing_inputs():
    assert contract_quantity(100000, .005, 100, 99, 20) == 25
    assert contract_quantity(None, .005, 100, 99, 20) is None
    assert contract_quantity(100000, .005, None, 99, 20) is None
    assert contract_quantity(100000, .005, 100, 99, None) is None


def test_return_levels_use_frozen_quantiles_and_invalid_geometry():
    long = {"predictive":True, "expected_return":.02, "return_quantiles":{"p10_return":-.03, "p25_return":-.01, "p75_return":.04, "p90_return":.07}}
    result = return_risk_levels("LONG", long)
    assert result["return_space_stop"] == -.03 and result["base_target_return"] == .04 and result["extended_target_return"] == .07
    invalid = return_risk_levels("LONG", {**long, "return_quantiles":{**long["return_quantiles"], "p10_return":.01}})
    assert invalid["risk_level_status"] == "INVALID_FORECAST_GEOMETRY" and invalid["return_space_stop"] is None


def test_current_active_return_levels_complete():
    levels = pd.read_csv(OUT / "return_risk_levels.csv")
    active = levels[levels.strategy_signal.isin(["LONG", "SHORT"])]
    assert len(active) == 10 and active.risk_level_status.eq("VALID_RETURN_SPACE_LEVELS").all()
    assert not active.return_space_stop.isna().any() and not active.base_reward_to_risk.isna().any()
    assert not active.exact_futures_pnl.any()


def test_event_incomplete_is_not_no_event(config):
    events = pd.read_csv(ROOT / config["event_registry_source"])
    result = assess_event_gate(events, "2026-10-03", 24, ASSETS)
    assert result["event_risk_status"] == "FUTURE_EVENT_COVERAGE_INCOMPLETE"
    assert result["event_risk_action"] == "DO_NOT_ASSUME_NO_EVENT" and result["event_name"] is None


def test_verified_event_gate_uses_governed_schedule_only():
    events = pd.DataFrame([{"event_subtype":"CPI", "scheduled_at":"2026-10-03T12:00:00Z", "future_date_status":"OFFICIALLY_VERIFIED"}])
    result = assess_event_gate(events, "2026-10-03", 24, ASSETS)
    assert result["event_blocked"] is True and result["event_risk_action"] == "REDUCE_OR_DEFER_NEW_RISK"
    assert result["scheduled_time_kst"].endswith("+09:00")


def test_no_political_directional_mapping(dashboard, handoff):
    text = json.dumps(dashboard).lower()
    assert "party_bullish" not in text and "party_bearish" not in text and "candidate_direction" not in text
    assert handoff["event_risk_gate_status"] == "PARTIAL_FUTURE_EVENT_COVERAGE_INCOMPLETE"


def test_portfolio_caps_are_configurable_governance(config):
    policy = config["portfolio_policy"]
    assert policy["per_trade_risk_budget_fraction"] == .005
    assert policy["portfolio_total_open_risk_cap_fraction"] == .02
    assert policy["cluster_open_risk_cap_fraction"] == .01
    assert policy["policy_label"] == "GOVERNANCE_RISK_ASSUMPTION_NOT_MODEL_OPTIMIZED"
    portfolio = json.loads((OUT / "portfolio_risk_snapshot.json").read_text())
    assert set(portfolio["clusters"]) == {"METALS", "ENERGY", "EQUITY_INDEX"}
    assert portfolio["clusters"]["METALS"]["same_direction_correlated_exposure"] is True
    assert portfolio["clusters"]["ENERGY"]["correlation_risk_status"] == "CONTEXT_UNAVAILABLE"


def test_no_risk_parameter_or_threshold_optimization():
    source = "\n".join((ROOT / path).read_text() for path in ["scripts/run_part7.py", "src/part7/signals.py", "src/part7/risk.py"])
    assert "GridSearch" not in source and "ParameterGrid" not in source and "parameter_sweep" not in source
    assert "for threshold in" not in source and "best_threshold" not in source
    registry = pd.read_csv(OUT / "strategy_policy_registry.csv")
    assert registry.optimized.eq(False).all()


def test_2026_outcomes_unused_and_historical_audit_is_pre2026(handoff):
    assert handoff["2026_outcomes_used"] is False
    audit = pd.read_csv(OUT / "strategy_research_audit.csv")
    assert len(audit) == 35 and not audit["2026_outcomes_used"].any()
    assert audit.threshold_optimized.eq(False).all()
    assert audit.pnl_validity.eq("NOT_EXACT_FUTURES_PNL").all()


def test_overlapping_and_nonoverlapping_audit_labels_and_counts():
    audit = pd.read_csv(OUT / "strategy_research_audit.csv")
    fixed = audit[audit.target.isin(["5D", "10D", "20D"])]
    assert fixed.diagnostic_label.eq("OVERLAPPING_FORWARD_RETURN_RESEARCH_DIAGNOSTIC").all()
    nonoverlap = pd.read_csv(OUT / "non_overlapping_strategy_audit.csv")
    assert len(nonoverlap) == 10 and nonoverlap.diagnostic_label.eq("NON_OVERLAPPING_RETURN_RESEARCH").all()
    merged = nonoverlap.merge(audit, on=["asset", "target"], suffixes=("_non", "_all"))
    assert (merged.signal_count_non < merged.signal_count_all).all()


def test_nonoverlap_helper_prevents_forward_window_overlap():
    frame = pd.DataFrame({
        "observation_time": pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-06"], utc=True),
        "target_session": pd.to_datetime(["2020-01-05", "2020-01-06", "2020-01-10"], utc=True),
        "fold_id": [1,1,1],
    })
    result = non_overlapping_rows(frame)
    assert result.observation_time.tolist() == [pd.Timestamp("2020-01-01", tz="UTC"), pd.Timestamp("2020-01-06", tz="UTC")]


def test_dashboard_contract_has_all_assets_and_required_diagnostics(dashboard):
    assert [item["asset"] for item in dashboard["assets"]] == ASSETS
    assert dashboard["labels_ko"] and dashboard["portfolio_risk"] and dashboard["event_gate"]
    for item in dashboard["assets"]:
        assert item["horizon_evidence"] and item["return_risk_levels"] and item["historical_strategy_diagnostics"]
        assert item["limitations"] and item["position_sizing_contract"] and item["portfolio_risk_interaction"]


def test_no_arbitrary_score_or_executable_action_fabricated(dashboard, handoff):
    def keys(value):
        if isinstance(value, dict):
            return list(value) + [nested for item in value.values() for nested in keys(item)]
        if isinstance(value, list): return [nested for item in value for nested in keys(item)]
        return []
    assert not any(key.lower() in {"score", "confidence_score", "proprietary_score"} for key in keys(dashboard))
    assert handoff["trade_actions_generated"] is False
    assert handoff["exact_price_entries_stops_targets_fabricated"] is False


def test_deterministic_manifest_portable_and_secret_free(handoff):
    manifest = json.loads((OUT / "part7_manifest.json").read_text())
    assert manifest["deterministic_timestamp_policy"] == "FROZEN_RUNTIME_EVALUATION_DATE_NO_WALL_CLOCK_TIMESTAMP"
    assert handoff["deterministic_rerun"] == "PASS"
    files = [ROOT / "config/part7_strategy_v1.yaml", ROOT / "scripts/run_part7.py", *list((ROOT / "src/part7").glob("*.py")), OUT / "part7_manifest.json"]
    corpus = "\n".join(path.read_text(errors="ignore") for path in files)
    assert "/Users/" not in corpus and "/home/" not in corpus
    assert "FRED_API_KEY" not in corpus and "EIA_API_KEY" not in corpus


def test_ready_for_part8_despite_execution_input_blockers(handoff):
    assert handoff["ready_for_part8"] is True and handoff["blocking_issues"] == []
    assert handoff["dashboard_strategy_contract_ready"] is True
    assert handoff["position_sizing_contract_ready"] is True and handoff["current_contract_quantities_generated"] is False
    assert handoff["blocking_execution_inputs"] == ["DATA_STALE", "REFERENCE_PRICE_PROVIDER_REQUIRED", "CONTRACT_SPEC_REQUIRED", "ACCOUNT_EQUITY_REQUIRED"]
