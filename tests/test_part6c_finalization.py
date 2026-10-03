from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd
import pytest
import yaml

from src.part6b.oos import FeatureMeta
from src.part6b.preprocessing import calendar_control_column
from src.part6c.calibration import _split, continuous_residual_calibration, direction_calibration
from src.part6c.distribution import forecast_distribution, historical_terciles, market_state_probabilities
from src.part6c.final_fit import fit_final_component, latest_feature_row
from src.part6c.selection import select_components

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis/modeling/part6c"
PART6A = "2537b4fd00f5c1455336572c958293a28cbeede6"
PART6B = "1a6bec2690779a6cb4465f01c04dcb35bf7ec627"
ASSETS = ["NQ", "GC", "SI", "CL", "NG"]
TARGETS = ["5D", "10D", "20D", "ME0", "ME1", "ME2", "ME3"]
PACKAGES = ["nq_model_v1", "gold_model_v1", "silver_model_v1", "wti_model_v1", "ng_model_v1", "cross_asset_model_v1"]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def config(): return yaml.safe_load((ROOT / "config/part6c_modeling_v1.yaml").read_text())


@pytest.fixture(scope="module")
def handoff(): return json.loads((OUT / "part6c_handoff.json").read_text())


@pytest.fixture(scope="module")
def components(): return pd.read_csv(OUT / "final_target_components.csv")


@pytest.fixture(scope="module")
def snapshot(): return json.loads((OUT / "current_forecast_snapshot.json").read_text())


@pytest.fixture(scope="module")
def dashboard(): return json.loads((OUT / "dashboard_model_contract.json").read_text())


def test_part6a_frozen_commit_and_files_unchanged(config):
    assert config["part6a_frozen_commit"] == PART6A
    paths = ["analysis/modeling/part6a", "config/part6a_modeling_v1.yaml", "scripts/run_part6a.py", "src/part6a"]
    assert subprocess.run(["git", "diff", "--quiet", PART6A, "--", *paths], cwd=ROOT).returncode == 0


def test_part6b_frozen_commit_and_files_unchanged(config):
    assert config["part6b_frozen_commit"] == PART6B
    paths = ["analysis/modeling/part6b", "config/part6b_modeling_v1.yaml", "scripts/run_part6b.py", "src/part6b"]
    assert subprocess.run(["git", "diff", "--quiet", PART6B, "--", *paths], cwd=ROOT).returncode == 0


def test_all_frozen_part6b_tracked_hashes_match():
    manifest = json.loads((ROOT / "analysis/modeling/part6b/part6b_manifest.json").read_text())
    assert all(sha(ROOT / path) == expected for path, expected in manifest["tracked_output_hashes"].items())


def test_all_frozen_oos_hashes_validated_before_use():
    manifest = json.loads((ROOT / "analysis/modeling/part6b/part6b_manifest.json").read_text())
    assert len(manifest["generated_large_artifacts"]) == 35
    assert all(sha(ROOT / item["path"]) == item["sha256"] for item in manifest["generated_large_artifacts"])
    assert json.loads((OUT / "part6c_manifest.json").read_text())["frozen_part6b_oos_hashes_validated"] is True


def test_runner_does_not_rerun_part6b_competition_or_fdr():
    source = (ROOT / "scripts/run_part6c.py").read_text()
    assert "run_model_competition" not in source and "benjamini_hochberg" not in source
    assert "subprocess.run([sys.executable" not in source


def test_exact_asset_and_cross_asset_packages_frozen():
    registry = pd.read_csv(OUT / "final_model_registry.csv")
    assert registry.model_package_id.tolist() == PACKAGES
    assert registry.freeze_status.eq("FROZEN").all()
    cross = json.loads((OUT / "cross_asset_model_freeze.json").read_text())
    assert cross["model_package_id"] == "cross_asset_model_v1"
    assert cross["package_type"] == "DESCRIPTIVE_VALIDATED_RESEARCH_PACKAGE" and cross["predictive_model"] is False


def test_development_calibration_and_threshold_governance(handoff):
    assert handoff["2026_outcomes_used"] is False
    assert handoff["2026_features_used_for_post_freeze_inference"] is True
    states = pd.read_csv(OUT / "market_state_probabilities.csv")
    assert states.threshold_data_end.eq("2025-12-31").all()


def test_calibration_rejects_2026_rows(config):
    frame = pd.DataFrame({"observation_time": ["2026-01-01"], "fold_id": ["x"], "actual": [1.0], "prediction": [0.0]})
    with pytest.raises(ValueError, match="2026"):
        continuous_residual_calibration(frame, config["calibration"])
    with pytest.raises(ValueError, match="2026"):
        direction_calibration(frame, "BENCHMARK_FALLBACK", config["calibration"])


def test_final_fit_excludes_2026_outcomes_and_live_inference_allows_feature_only(config):
    frame = pd.DataFrame({
        "observation_time": ["2025-12-30", "2026-01-02"], "feature_cutoff_time": ["2025-12-30", "2026-01-02"],
        **{column: [0.1, np.nan] for column in ["target_5d", "target_10d", "target_20d", "target_ME0", "target_ME1", "target_ME2", "target_ME3"]},
    })
    component = pd.Series({"asset": "NQ", "target": "5D", "task": "continuous", "component_type": "BENCHMARK_FALLBACK", "model_family": "B0_ZERO", "variant": "BENCHMARK"})
    fitted = fit_final_component(component, frame, {}, config)
    assert fitted["training_rows"] == 1 and fitted["training_end"].startswith("2025")
    live, info = latest_feature_row(frame, [], {})
    assert live is not None and info["forecast_as_of"].startswith("2026")


def _candidate_rows():
    return pd.DataFrame([
        {"asset":"NQ", "target":"5D", "task":"continuous", "model_family":"RIDGE", "variant":"ALL_EXECUTABLE", "aggregate_loss":.2, "benchmark_delta":.1, "n_oos":100, "eligible_fold_count":2},
        {"asset":"NQ", "target":"5D", "task":"continuous", "model_family":"OLS", "variant":"CORE_ONLY", "aggregate_loss":.2, "benchmark_delta":.1, "n_oos":100, "eligible_fold_count":2},
    ])


def _benchmark_rows(task="continuous"):
    models = ["B0_ZERO", "B1_EXPANDING_MEAN"] if task == "continuous" else ["B2_BASE_RATE"]
    return pd.DataFrame([{"asset":"NQ", "target":"5D", "task":task, "model_family":model, "variant":"BENCHMARK", "aggregate_loss":.4 + i*.1, "benchmark_delta":0, "n_oos":100, "eligible_fold_count":2} for i, model in enumerate(models)])


def test_shortlist_selection_is_deterministic_and_exact_ties_prefer_core():
    one = select_components(_candidate_rows(), _benchmark_rows("direction"), {"NQ":"nq_model_v1"}, ["NQ"], ["5D"])
    two = select_components(_candidate_rows(), _benchmark_rows("direction"), {"NQ":"nq_model_v1"}, ["NQ"], ["5D"])
    pd.testing.assert_frame_equal(one, two)
    assert one.loc[one.task.eq("continuous"), "model_family"].iloc[0] == "OLS"


def test_frozen_selection_minimizes_loss_for_both_tasks(components):
    shortlist = pd.read_csv(ROOT / "analysis/modeling/part6b/asset_model_shortlist.csv")
    for row in components[components.predictive].itertuples(index=False):
        candidates = shortlist[shortlist.asset.eq(row.asset) & shortlist.target.eq(row.target) & shortlist.task.eq(row.task)]
        assert row.frozen_part6b_aggregate_loss == pytest.approx(candidates.aggregate_loss.min())


def test_empty_shortlist_uses_nonpredictive_governed_benchmarks():
    selected = select_components(pd.DataFrame(columns=_candidate_rows().columns), pd.concat([_benchmark_rows(), _benchmark_rows("direction")]), {"NQ":"nq_model_v1"}, ["NQ"], ["5D"])
    assert set(selected.model_family) == {"B0_ZERO", "B2_BASE_RATE"}
    assert selected.component_type.eq("BENCHMARK_FALLBACK").all() and not selected.predictive.any()
    assert selected.selection_source.eq("NO_VALIDATED_PART6B_SHORTLIST_FALLBACK").all()


def test_cl_has_no_fabricated_predictive_model(components, handoff):
    cl = components[components.asset.eq("CL")]
    assert len(cl) == 14 and not cl.predictive.any()
    assert cl.model_component_status.eq("BENCHMARK_FALLBACK_NO_VALIDATED_PREDICTIVE_MODEL").all()
    assert handoff["CL_predictive_shortlist_exists"] is False and handoff["CL_fallback_policy_applied"] is True


@pytest.mark.parametrize("target", ["5D", "10D", "20D"])
def test_fixed_targets_have_no_calendar_control(config, target):
    assert config["calendar_controls"][target] is None and calendar_control_column(target) is None


@pytest.mark.parametrize("target", ["ME0", "ME1", "ME2", "ME3"])
def test_me_targets_have_only_target_specific_calendar_control(config, target):
    assert config["calendar_controls"][target] == f"calendar__days_to_target_{target}"
    assert calendar_control_column(target) == config["calendar_controls"][target]


def test_unverified_target_session_is_null(snapshot):
    for asset in snapshot["assets"]:
        for target in TARGETS:
            row = asset["selected_component_by_target"][target]
            assert row["target_session"] is None and row["target_session_status"] == "OFFICIAL_EXACT_SESSION_NOT_VERIFIED"


def test_empirical_residual_calibration_and_chronological_split(config):
    n = 1000
    frame = pd.DataFrame({"observation_time": pd.date_range("2010-01-01", periods=n), "fold_id": np.arange(n), "actual": np.arange(n)/100, "prediction": np.arange(n)/100 - .25})
    first, last = _split(frame, .7)
    assert len(first) == 700 and len(last) == 300 and first.observation_time.max() < last.observation_time.min()
    summary, residuals = continuous_residual_calibration(frame, config["calibration"])
    assert np.allclose(residuals, .25) and summary["diagnostic_label"] == "POST_SELECTION_CALIBRATION_DIAGNOSTIC"
    assert {"coverage_50", "coverage_80", "coverage_90"} <= set(summary)


def test_direction_calibrator_uses_evaluation_brier_and_oos_probabilities(config):
    n = 1000
    actual = np.tile([0, 1], n // 2)
    probability = np.where(actual, .9, .1)
    frame = pd.DataFrame({"observation_time": pd.date_range("2010-01-01", periods=n), "fold_id": np.arange(n), "actual": actual, "prediction": probability})
    summary, _ = direction_calibration(frame, "SELECTED_PREDICTIVE_MODEL", config["calibration"])
    scores = summary["candidate_evaluation_brier"]
    assert summary["calibration_method"] == min(scores, key=scores.get)
    assert summary["calibration_rows"] == 700 and summary["evaluation_rows"] == 300


def test_distribution_quantiles_monotonic_and_probability_bounded():
    result = forecast_distribution(.01, np.linspace(-.2, .2, 1001))
    quantiles = [result[name] for name in ["p05_return", "p10_return", "p25_return", "median_return", "p75_return", "p90_return", "p95_return"]]
    assert quantiles == sorted(quantiles) and 0 <= result["probability_return_gt_0"] <= 1


def test_market_state_probabilities_sum_to_one_and_pre2026_guard():
    result = market_state_probabilities(0, np.linspace(-1, 1, 1001), -.3, .3)
    assert result["bear_probability"] + result["base_probability"] + result["bull_probability"] == pytest.approx(1)
    assert result["state_probability_label"] == "HISTORICAL_RETURN_TERCILE_STATE_PROBABILITIES"
    with pytest.raises(ValueError, match="2026"):
        historical_terciles(pd.Series([1.0]), pd.Series(["2026-01-01"]))


def test_monthly_outputs_complete_and_probabilities_valid():
    monthly = pd.read_csv(OUT / "monthly_forecast_distribution.csv")
    states = pd.read_csv(OUT / "market_state_probabilities.csv")
    assert len(monthly) == len(states) == 20
    assert np.allclose(states[["bear_probability", "base_probability", "bull_probability"]].sum(axis=1), 1)
    assert states.state_probability_label.eq("HISTORICAL_RETURN_TERCILE_STATE_PROBABILITIES").all()
    assert states.event_scenario_probability.isna().all()


def test_current_probabilities_bounded(snapshot):
    for asset in snapshot["assets"]:
        for row in asset["selected_component_by_target"].values():
            assert 0 <= row["probability_return_gt_0"] <= 1
            assert 0 <= row["direction_probability"] <= 1
            if row["calibrated_direction_probability"] is not None:
                assert 0 <= row["calibrated_direction_probability"] <= 1


def test_no_exact_futures_price_fabricated_and_no_proxy_source(snapshot):
    for asset in snapshot["assets"]:
        for row in asset["selected_component_by_target"].values():
            assert row["reference_price_status"] == "REFERENCE_PRICE_PROVIDER_REQUIRED"
            assert row["reference_price"] is row["expected_price"] is row["median_price"] is row["price_interval"] is None


def test_dashboard_has_assets_provenance_evidence_and_limitations(dashboard):
    assert [item["asset"] for item in dashboard["assets"]] == ASSETS
    assert dashboard["model_provenance"]["part6b_frozen_commit"] == PART6B
    for item in dashboard["assets"]:
        assert item["feature_evidence"] and item["part6b_evidence_linkage"] and item["limitations"]
        for component in item["selected_component_by_target"].values():
            assert "final_input_feature_ids" in component and "oos_benchmark_improvement" in component
            assert component["calibration_method"] == "EMPIRICAL_OOS_RESIDUAL_DISTRIBUTION"
            assert {"coverage_50", "coverage_80", "coverage_90"} <= set(component["calibration_diagnostics"])


def test_unsupported_event_probabilities_and_political_assumptions_are_null(dashboard, handoff):
    assert all(item["event_scenario_probability"] is None and item["directional_assumption"] is None for item in dashboard["event_context"])
    assert handoff["event_specific_scenario_probabilities_fabricated"] is False
    assert handoff["political_directional_assumptions_generated"] is False


def test_no_arbitrary_score_trade_or_execution_contract(dashboard, handoff):
    text = json.dumps(dashboard).lower()
    assert "arbitrary_score" not in text and "position_size" not in text and "entry_price" not in text and "stop_price" not in text
    assert handoff["trade_recommendations_generated"] is False


def test_manifest_is_deterministic_portable_and_secret_free(handoff):
    manifest = json.loads((OUT / "part6c_manifest.json").read_text())
    assert manifest["deterministic_timestamp_policy"] == "NO_WALL_CLOCK_TIMESTAMP"
    assert handoff["deterministic_rerun"] == "PASS"
    corpus = "\n".join(path.read_text(errors="ignore") for path in [ROOT / "scripts/run_part6c.py", ROOT / "config/part6c_modeling_v1.yaml", OUT / "part6c_manifest.json"])
    assert "/Users/" not in corpus and "/home/" not in corpus and "FRED_API_KEY" not in corpus and "EIA_API_KEY" not in corpus


def test_required_component_contract_and_counts(components, handoff):
    required = {"asset", "model_package_id", "target", "task", "component_type", "model_family", "variant", "selection_source", "frozen_part6b_aggregate_loss", "frozen_part6b_benchmark_delta", "oos_sample_size", "eligible_fold_count", "final_hyperparameters", "final_feature_ids", "calibration_method", "limitations"}
    assert required <= set(components) and len(components) == 70
    assert components.predictive.sum() == handoff["selected_predictive_component_count"] == 28
    assert (~components.predictive).sum() == handoff["benchmark_fallback_component_count"] == 42


def test_ready_for_part7_without_blockers(handoff):
    assert handoff["dashboard_model_contract_ready"] is True
    assert handoff["monthly_distribution_complete"] is True and handoff["market_state_probabilities_complete"] is True
    assert handoff["ready_for_part7"] is True and handoff["blocking_issues"] == []
