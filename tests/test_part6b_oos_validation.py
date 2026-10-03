from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

import numpy as np
import pandas as pd
import pytest
import yaml

from src.part6b.decisions import family_decisions, feature_decisions
from src.part6b.fdr import benjamini_hochberg
from src.part6b.inference import HAC_LAGS, incremental_inference
from src.part6b.model_families import build_inner_folds, inner_splits
from src.part6b.oos import FeatureMeta, _columns_for_ids, load_feature_metadata, target_sessions
from src.part6b.preprocessing import FoldPreprocessor, add_calendar_controls, calendar_control_column

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis/modeling/part6b"
FROZEN = "2537b4fd00f5c1455336572c958293a28cbeede6"
ASSETS = ["NQ", "GC", "SI", "CL", "NG"]
TARGETS = ["5D", "10D", "20D", "ME0", "ME1", "ME2", "ME3"]


@pytest.fixture(scope="module")
def config(): return yaml.safe_load((ROOT / "config/part6b_modeling_v1.yaml").read_text())


@pytest.fixture(scope="module")
def handoff(): return json.loads((OUT / "part6b_handoff.json").read_text())


@pytest.fixture(scope="module")
def metadata(): return load_feature_metadata(ROOT)


def test_consumes_frozen_part6a_interface(config):
    assert config["part6a_frozen_commit"] == FROZEN
    assert config["outer_fold_source"] == "analysis/modeling/part6a/walk_forward_folds.csv"


def test_part6a_tracked_outputs_not_modified(handoff): assert handoff["part6a_modified"] is False


def test_all_assets_modeled(handoff): assert handoff["assets"] == ASSETS


def test_development_is_strictly_pre_2026(config, handoff):
    assert str(config["research_end"]) == "2025-12-31"
    assert handoff["2026_outcomes_used"] is False


def test_no_2026_targets_in_predictions():
    manifest = pd.read_csv(OUT / "oos_prediction_manifest.csv")
    assert not manifest.contains_2026_outcomes.astype(bool).any()
    assert pd.to_datetime(manifest.maximum_observation_time, utc=True).max() < pd.Timestamp("2026-01-01", tz="UTC")


def test_no_random_split_and_outer_time_order():
    source = (ROOT / "src/part6b/oos.py").read_text()
    assert "train_test_split" not in source and "KFold(" not in source
    folds = pd.read_csv(ROOT / "analysis/modeling/part6a/walk_forward_folds.csv")
    assert (pd.to_datetime(folds.train_end) < pd.to_datetime(folds.validation_start)).all()


def test_inner_splits_never_see_future():
    splits = inner_splits(1200)
    assert splits and all(train.max() < valid.min() for train, valid in splits)


def test_inner_preprocessing_is_local_to_each_inner_train():
    frame = pd.DataFrame({
        "observation_time": pd.date_range("2010-01-01", periods=600, tz="UTC"),
        "x": np.arange(600, dtype=float), "regime": ["A"] * 600,
    })
    y = np.linspace(-1, 1, 600)
    policy = {"minimum_training_rows": 100, "minimum_validation_rows": 100, "maximum_splits": 3}
    baseline = build_inner_folds(frame, y, ["x"], ["regime"], policy)
    changed = frame.copy()
    first_future_start = baseline[0].validation_indices.min()
    changed.loc[first_future_start:, "x"] = 1_000_000
    changed.loc[first_future_start:, "regime"] = "FUTURE_ONLY"
    rerun = build_inner_folds(changed, y, ["x"], ["regime"], policy)
    pd.testing.assert_series_equal(baseline[0].preprocessor.medians_, rerun[0].preprocessor.medians_)
    pd.testing.assert_series_equal(baseline[0].preprocessor.means_, rerun[0].preprocessor.means_)
    pd.testing.assert_series_equal(baseline[0].preprocessor.scales_, rerun[0].preprocessor.scales_)
    assert baseline[0].preprocessor.categories_ == rerun[0].preprocessor.categories_ == {"regime": ["A"]}


def test_training_only_preprocessor_and_unknown_regime_safe():
    train = pd.DataFrame({"x": [1.0, np.nan, 3.0], "regime": ["A", "B", "A"]}, index=pd.date_range("2020-01-01", periods=3, tz="UTC"))
    valid = pd.DataFrame({"x": [100.0], "regime": ["UNSEEN"]}, index=pd.date_range("2021-01-01", periods=1, tz="UTC"))
    prep = FoldPreprocessor(["x"], ["regime"]).fit(train)
    matrix, _, names = prep.transform(valid)
    assert prep.medians_["x"] == 2 and prep.fitted_index_max_.year == 2020
    assert np.isfinite(matrix).all() and "regime=UNSEEN" not in names


def test_feature_historical_start_and_allowed_horizons(metadata):
    assert metadata["SI_GROWTH"].allowed_horizons == ("ME1", "ME2", "ME3")
    lineage = pd.read_csv(ROOT / "analysis/modeling/part6a/matrix_feature_lineage.csv")
    assert pd.to_datetime(lineage.historical_start, errors="coerce").notna().all()


def test_blocked_and_options_remain_excluded(metadata, handoff):
    assert not metadata["NG_WEATHER_FORECAST"].executable
    assert not metadata["NQ_VXN"].executable
    assert handoff["options_status"] == "DEFERRED_LICENSE_REQUIRED"


@pytest.mark.parametrize("model", ["B0_ZERO", "B1_EXPANDING_MEAN", "B2_BASE_RATE", "RIDGE", "ELASTIC_NET", "LOGISTIC_L2"])
def test_required_model_exists(model):
    registry = pd.read_csv(OUT / "model_registry.csv")
    assert model in set(registry.model_id)


def test_oos_prediction_contract_and_fold_ids():
    manifest = pd.read_csv(OUT / "oos_prediction_manifest.csv")
    sample = pd.read_csv(ROOT / manifest.iloc[0].path, nrows=10)
    required = {"observation_time", "target_session", "actual", "prediction", "fold_id", "model_id", "variant_id", "training_end"}
    assert required <= set(sample) and sample.fold_id.notna().all()
    assert (pd.to_datetime(sample.observation_time, utc=True) > pd.to_datetime(sample.training_end, utc=True)).all()


@pytest.mark.parametrize(("target", "lag"), [("5D", 4), ("10D", 9), ("20D", 19)])
def test_hac_lag_governance(target, lag): assert HAC_LAGS[target] == lag


@pytest.mark.parametrize("target", ["ME0", "ME1", "ME2", "ME3"])
def test_month_end_inference_aggregates_destination_month(target):
    frame = pd.DataFrame({"target_session": ["2020-01-31", "2020-01-31", "2020-02-28"], "loss_improvement": [1, 3, -1]})
    result = incremental_inference(frame, target)
    assert result["effective_n"] == 2 and result["inference_method"] == "DESTINATION_MONTH_AGGREGATED"


def test_bh_alpha_and_monotonicity(config):
    assert config["fdr_alpha"] == .05
    q = benjamini_hochberg([.01, .02, .8])
    assert np.all(np.diff(q) >= 0)


def _synthetic_meta(eligibility="CORE_CANDIDATE", source_role="OFFICIAL", executable=True, pit="PIT_SAFE"):
    return FeatureMeta("X", "NQ", "rates", eligibility, source_role, ("5D",), executable, pit, ("x",))


def _evidence_row(target, task, q, improvement, *, unit_type="feature", unit_id="X"):
    return {"asset":"NQ", "target":target, "task":task, "unit_type":unit_type, "unit_id":unit_id, "global_primary_q":q, "secondary_q":q if target == "20D" else np.nan, "absolute_loss_improvement":improvement, "n_oos":100}


def _stability_row(target, task, share, *, unit_type="feature", unit_id="X"):
    return {"asset":"NQ", "target":target, "task":task, "unit_type":unit_type, "unit_id":unit_id, "eligible_fold_count":5, "positive_fold_share":share, "instability_flag":False}


def test_twenty_day_alone_and_research_only_cannot_be_core():
    tests = pd.DataFrame([_evidence_row("20D", "continuous", np.nan, 1.0)])
    stability = pd.DataFrame([_stability_row("20D", "continuous", 1.0)])
    result = feature_decisions({"X": _synthetic_meta()}, tests, stability, pd.DataFrame())
    assert result.iloc[0].part6b_decision != "CORE_RETAINED"
    tests.loc[0, "target"] = "5D"; tests.loc[0, "global_primary_q"] = .001
    stability.loc[0, "target"] = "5D"
    result = feature_decisions({"X": _synthetic_meta("RESEARCH_ONLY", "RESEARCH_ONLY")}, tests, stability, pd.DataFrame())
    assert result.iloc[0].part6b_decision == "SECONDARY_CONTEXT"


def test_core_rule_deterministic_and_rejection_possible():
    tests = pd.DataFrame([_evidence_row("5D", "continuous", .01, .1)])
    stability = pd.DataFrame([_stability_row("5D", "continuous", .7)])
    one = feature_decisions({"X": _synthetic_meta()}, tests, stability, pd.DataFrame())
    two = feature_decisions({"X": _synthetic_meta()}, tests, stability, pd.DataFrame())
    pd.testing.assert_frame_equal(one, two); assert one.iloc[0].part6b_decision == "CORE_RETAINED"
    tests.loc[0, "absolute_loss_improvement"] = -.1
    assert feature_decisions({"X": _synthetic_meta()}, tests, stability, pd.DataFrame()).iloc[0].part6b_decision.startswith("REJECTED")


def test_old_si_seasonality_cross_cell_pattern_cannot_create_core():
    tests = pd.DataFrame([
        _evidence_row("5D", "direction", .01, -.2),
        _evidence_row("ME0", "direction", .30, .1),
        _evidence_row("ME3", "continuous", .20, .2),
    ])
    stability = pd.DataFrame([
        _stability_row("5D", "direction", .40),
        _stability_row("ME0", "direction", .70),
        _stability_row("ME3", "continuous", .40),
    ])
    result = feature_decisions({"X": _synthetic_meta()}, tests, stability, pd.DataFrame()).iloc[0]
    assert result.part6b_decision == "CONDITIONAL_RETAINED"
    assert result.support_target == "ME0" and result.support_task == "direction"
    assert result.support_global_primary_q == pytest.approx(.30)


def test_family_decision_does_not_mix_significance_direction_and_fold_share():
    feature_table = pd.DataFrame([{"asset":"NQ", "feature_family":"rates"}])
    tests = pd.DataFrame([
        _evidence_row("5D", "direction", .01, -.2, unit_type="family", unit_id="rates"),
        _evidence_row("ME0", "continuous", .20, .1, unit_type="family", unit_id="rates"),
    ])
    stability = pd.DataFrame([
        _stability_row("5D", "direction", .70, unit_type="family", unit_id="rates"),
        _stability_row("ME0", "continuous", .60, unit_type="family", unit_id="rates"),
    ])
    result = family_decisions(feature_table, tests, stability).iloc[0]
    assert result.part6b_family_status == "CONDITIONAL_OOS"
    assert result.support_target == "ME0" and result.support_global_primary_q == pytest.approx(.20)


@pytest.mark.parametrize("target", ["5D", "10D", "20D"])
def test_fixed_targets_have_no_month_end_calendar_control(target):
    numeric, categorical = _columns_for_ids({}, [], target)
    assert numeric == [] and categorical == []


def test_me_calendar_controls_are_target_specific_and_price_independent():
    base = pd.DataFrame({"observation_time": ["2020-01-15T00:00:00Z"], "future_price": [1.0]})
    changed = base.assign(future_price=999999.0)
    first, second = add_calendar_controls(base), add_calendar_controls(changed)
    expected = {"ME0": 16.0, "ME1": 45.0, "ME2": 76.0, "ME3": 106.0}
    for target, days in expected.items():
        column = calendar_control_column(target)
        assert _columns_for_ids({}, [], target)[0] == [column]
        assert first.loc[0, column] == days
        assert first.loc[0, column] == second.loc[0, column]


def test_calendar_control_is_not_a_registered_feature_or_fdr_unit():
    decisions = pd.read_csv(OUT / "feature_decisions.csv")
    fdr = pd.read_csv(OUT / "multiple_testing_fdr.csv")
    assert not decisions.feature_id.astype(str).str.startswith("CALENDAR").any()
    assert not fdr.unit_id.astype(str).str.startswith("CALENDAR").any()


def test_prior_nq_fdr_facts_preserved(handoff):
    assert handoff["NQ_part3_prior_global_fdr_significant_count"] == 0
    assert handoff["NQ_part4_prior_global_fdr_significant_count"] == 0


def test_coefficients_are_fold_derived():
    frame = pd.read_csv(OUT / "coefficient_stability.csv")
    assert frame.fold_count.ge(1).all() and {"positive_sign_share", "negative_sign_share", "nonzero_share"} <= set(frame)


def test_fixed_subsamples(config):
    assert list(config["subsample_boundaries"]) == ["PRE_2018", "2018_2021", "2022_2025"]


def test_frozen_regimes_not_refit_and_small_samples_labeled():
    source = (ROOT / "src/part6b/oos.py").read_text()
    assert "regime" in source and "KMeans" not in source
    frame = pd.read_csv(OUT / "regime_stability.csv")
    assert "INSUFFICIENT_SAMPLE" in set(frame.status)


def test_missingness_complete_case_nonfuture():
    frame = pd.read_csv(OUT / "missingness_sensitivity.csv")
    assert set(frame.status) <= {"AVAILABLE", "INSUFFICIENT_SAMPLE"}
    assert frame.median_imputation_n.ge(0).all() and frame.complete_case_n.ge(0).all()


def test_no_roll_calendar_fabricated():
    frame = pd.read_csv(OUT / "roll_sensitivity.csv")
    assert set(frame.roll_status) == {"LIMITED_NO_EXACT_ROLL_MAP"}
    assert not frame.sensitivity_run.astype(bool).any()


def test_gold_silver_ratio_remains_research_only(metadata): assert metadata["SI_GOLD_SILVER_RATIO"].eligibility == "RESEARCH_ONLY"


def test_frozen_source_timing_contracts():
    audit = pd.read_csv(ROOT / "analysis/modeling/part6a/source_availability_policy_audit.csv")
    for family in ["CFTC", "EIA", "H15"]:
        assert audit.source_family.astype(str).str.contains(family, case=False).any()


def test_ng_weather_forecast_leakage_absent():
    decisions = pd.read_csv(OUT / "feature_decisions.csv")
    row = decisions[decisions.feature_id.eq("NG_WEATHER_FORECAST")].iloc[0]
    assert not bool(row.executable) and row.part6b_decision == "REJECTED_PIT_RISK"


def test_cross_asset_fixed_lags_fdr_and_noncausal(config):
    frame = pd.read_csv(OUT / "cross_asset_lead_lag.csv")
    assert sorted(frame.lag_sessions.unique()) == sorted(config["cross_asset_lags"])
    assert frame.bh_q.notna().all() and not frame.causal_claim.astype(bool).any()


def test_event_governance_no_pre_result_or_fabricated_consensus():
    frame = pd.read_csv(OUT / "event_family_status.csv")
    assert frame.consensus.isna().all() and frame.surprise.isna().all()
    election = frame[frame.event_family.eq("US_ELECTION")].iloc[0]
    assert bool(election.result_available_at_required) and pd.isna(election.political_direction_mapping)


def test_event_small_samples_and_fdr():
    frame = pd.read_csv(OUT / "event_window_results.csv")
    assert frame.loc[frame.n_events.lt(10), "raw_p"].isna().all()
    tested = frame[frame.sample_status.eq("STATISTICALLY_TESTED") & frame.raw_p.notna()]
    assert tested.bh_q.notna().all()


def test_no_part6c_or_part7_outputs(handoff):
    for key in ["2026_current_forecasts_generated", "scenario_probabilities_generated", "monthly_expected_values_generated", "trade_recommendations_generated"]:
        assert handoff[key] is False


def test_deterministic_manifest_and_no_personal_paths_or_secrets():
    manifest = json.loads((OUT / "part6b_manifest.json").read_text())
    assert manifest["deterministic_timestamp_policy"] == "NO_WALL_CLOCK_TIMESTAMP"
    for relative, expected in manifest["tracked_output_hashes"].items():
        assert hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == expected
    files = [ROOT / "scripts/run_part6b.py", ROOT / "config/part6b_modeling_v1.yaml", *OUT.glob("*")]
    text = "\n".join(path.read_text(errors="ignore") for path in files if path.is_file())
    assert not re.search(r"(?:/Users/|[A-Za-z]:\\Users\\)[A-Za-z0-9._-]+", text)
    assert not re.search(r"(?:AKIA[0-9A-Z]{16}|-----BEGIN .*PRIVATE KEY-----|(?:FRED|EIA)_API_KEY\s*=\s*['\"][^'\"]+)", text)


def test_every_asset_target_has_aggregate_evaluation():
    frame = pd.read_csv(OUT / "aggregate_model_performance.csv")
    assert {(a, t) for a in ASSETS for t in TARGETS} <= set(zip(frame.asset, frame.target))
