from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from src.modeling.benchmarks import benchmark_fold
from src.modeling.contracts import EventRecord
from src.modeling.dataset import build_minimal_matrix
from src.modeling.events import validate_event
from src.modeling.pit import backward_asof_join, expanding_prior_zscore, training_only_zscore
from src.modeling.registry import load_event_registry, load_feature_registry, load_modeling_config
from src.modeling.splits import expanding_walk_forward_folds
from src.modeling.targets import build_research_targets


ROOT = Path(__file__).resolve().parents[1]
BASE = "245f62261d7b5e34192d399b1449dc1a4e24245c"
OUTPUT = ROOT / "analysis/modeling/part6a"
ASSETS = {"NQ", "GC", "SI", "CL", "NG"}
TARGETS = ["target_5d", "target_10d", "target_20d", "target_ME0", "target_ME1", "target_ME2", "target_ME3"]


def feature_map():
    return {row.feature_id: row for row in load_feature_registry()}


def test_all_assets_and_required_gold_silver_candidates_are_registered():
    features = feature_map()
    assert {row.asset for row in features.values()} == ASSETS
    assert {"GC_ETF_FLOW", "GC_CENTRAL_BANK_BUYING", "GC_INVENTORY"} <= features.keys()
    assert {"SI_GOLD_SILVER_RATIO", "SI_CHINA_INDUSTRIAL_PROXY", "SI_INVENTORY"} <= features.keys()
    assert features["GC_ETF_FLOW"].model_eligibility == "DEFERRED_PROVIDER"
    assert features["GC_CENTRAL_BANK_BUYING"].allowed_horizons == ["ME1", "ME2", "ME3"]
    assert features["SI_GOLD_SILVER_RATIO"].model_eligibility == "RESEARCH_ONLY"


def test_event_taxonomy_separates_elections_legislation_and_policy_timing():
    registry = load_event_registry()
    families = {row["event_family"]: row for row in registry["families"]}
    political = {"US_ELECTION", "US_LEGISLATION", "US_FISCAL", "US_TRADE_POLICY", "US_SANCTIONS", "EXECUTIVE_ACTION", "US_REGULATION", "GEOPOLITICAL_POLICY"}
    assert political <= families.keys()
    assert {"ELECTION_SCHEDULED", "ELECTION_RESULT", "CONGRESSIONAL_CONTROL_DETERMINATION"} <= set(families["US_ELECTION"]["subtypes"])
    assert set(registry["legislative_stages"]) == set(families["US_LEGISLATION"]["subtypes"])
    assert registry["future_unknown_dates"] is None
    assert registry["political_direction_mapping"] is None
    assert registry["directional_effect"] is None
    assert registry["timing_fields"] == ["scheduled_at", "announced_at", "available_at", "effective_at", "result_available_at"]


def _event(**overrides):
    values = dict(
        event_id="e1", event_family="US_ELECTION", event_subtype="ELECTION_RESULT",
        title="Election result", policy_domain="government", stage="ELECTION_RESULT", status="PUBLISHED",
        official_source="FEC", source_url_or_identity="official", source_role="PRIMARY",
        verification_status="VERIFIED", result_known=True,
        available_at="2024-11-06T02:00:00Z", result_available_at="2024-11-06T03:00:00Z",
    )
    values.update(overrides)
    return EventRecord.model_validate(values)


def test_election_result_cannot_be_exposed_before_result_available_at():
    with pytest.raises(ValueError, match="result_available_at"):
        validate_event(_event())
    safe = _event(available_at="2024-11-06T03:00:00Z")
    assert validate_event(safe).result_known
    with pytest.raises(Exception):
        _event(directional_effect="UP")


def test_backward_asof_never_consumes_or_backfills_future_release():
    calendar = pd.DataFrame({"observation_time": pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-04"], utc=True)})
    releases = pd.DataFrame({"available_at": pd.to_datetime(["2020-01-03"], utc=True), "value": [7.0]})
    result = backward_asof_join(calendar, releases)
    assert result.loc[:1, "value"].isna().all()
    assert result.loc[2, "value"] == 7.0
    assert result.loc[2, "available_at"] <= result.loc[2, "observation_time"]


def test_normalization_is_prior_only_or_training_only():
    original = pd.Series(np.arange(1.0, 31.0))
    before = expanding_prior_zscore(original, min_periods=3)
    after = expanding_prior_zscore(pd.concat([original, pd.Series([1e12])], ignore_index=True), min_periods=3)
    pd.testing.assert_series_equal(before, after.iloc[:-1].reset_index(drop=True))
    scored = training_only_zscore(pd.Series([1.0, 2.0, 3.0]), pd.Series([1e9]))
    assert scored.iloc[0] == pytest.approx((1e9 - 2.0) / np.std([1.0, 2.0, 3.0]))
    config = load_modeling_config()
    assert set(config["normalization"]) == {"EXPANDING_PRIOR_ONLY", "FOLD_TRAINING_ONLY"}
    assert "FULL_SAMPLE_ZSCORE" in config["forbidden_normalization"]


def test_target_contract_month_end_and_strict_2026_outcome_lock():
    dates = pd.to_datetime(["2025-11-28", "2025-12-01", "2025-12-30", "2025-12-31", "2026-01-02", "2026-01-30"], utc=True)
    prices = pd.DataFrame({"date": dates, "Close": [100.0, 101.0, 102.0, 103.0, 200.0, 250.0]})
    targets = build_research_targets(prices)
    dec1 = targets.loc[targets.observation_time.eq(pd.Timestamp("2025-12-01", tz="UTC"))].iloc[0]
    assert dec1.target_ME0 == pytest.approx(103 / 101 - 1)
    assert dec1.target_ME0_session == pd.Timestamp("2025-12-31", tz="UTC")
    assert pd.isna(dec1.target_ME1)  # January 2026 outcome is locked, even on a 2025 row.
    assert targets.loc[targets.observation_time.dt.year.eq(2026), TARGETS].isna().all().all()
    assert set(targets.target_source_role) == {"HISTORICAL_CONTINUOUS_AUXILIARY"}
    assert set(targets.target_validity) == {"VALID_FOR_RESEARCH_FORECAST_TARGETS_ONLY"}
    assert set(targets.pnl_validity) == {"NOT_VALID_FOR_EXACT_FUTURES_PNL"}


def test_target_registry_distinguishes_20d_from_calendar_month_end():
    config = load_modeling_config()
    targets = {row["target_id"]: row for row in config["targets"]}
    assert targets["20D"]["role"] == "MONTHLY_APPROXIMATION_HORIZON"
    assert targets["20D"]["kind"] == "trading_session_forward"
    assert {targets[key]["kind"] for key in ["ME0", "ME1", "ME2", "ME3"]} == {"calendar_month_end"}
    assert [targets[key]["month_offset"] for key in ["ME0", "ME1", "ME2", "ME3"]] == [0, 1, 2, 3]
    assert config["options_model_status"] == "DEFERRED_LICENSE_REQUIRED"


def test_walk_forward_chronology_and_2026_exclusion():
    dates = pd.Series(pd.date_range("2010-01-01", "2026-09-01", freq="B", tz="UTC"))
    folds = expanding_walk_forward_folds("NQ", dates)
    assert (pd.to_datetime(folds.train_end) < pd.to_datetime(folds.validation_start)).all()
    assert (pd.to_datetime(folds.validation_end) <= pd.Timestamp("2025-12-31")).all()
    assert folds.validation_start.str[:4].astype(int).max() == 2025
    assert folds.train_start.nunique() == 1


def test_benchmark_prediction_uses_training_sample_only():
    matrix = pd.DataFrame({
        "observation_time": pd.to_datetime(["2020-01-01", "2020-06-01", "2021-01-01", "2021-06-01"], utc=True),
        "target_5d": [0.1, 0.3, 99.0, -99.0],
    })
    fold = pd.Series(dict(asset="NQ", fold_id="NQ_2021", train_start="2020-01-01", train_end="2020-12-31", validation_start="2021-01-01", validation_end="2021-12-31"))
    rows = benchmark_fold(matrix, fold, "target_5d")
    b1 = next(row for row in rows if row["benchmark"] == "B1_EXPANDING_HISTORICAL_MEAN")
    assert b1["prediction"] == pytest.approx(0.2)
    assert b1["prediction_source"] == "TRAINING_ONLY"
    assert not b1["includes_2026"]


def test_frequency_and_release_availability_governance():
    features = feature_map()
    low_frequency = [row for row in features.values() if row.data_frequency in {"monthly", "quarterly"}]
    assert low_frequency and any(row.model_eligibility == "LOW_FREQUENCY_CONTEXT" for row in low_frequency)
    for feature_id in ["NQ_CFTC", "GC_CFTC", "SI_CFTC", "CL_CFTC", "NG_CFTC"]:
        assert features[feature_id].available_at_rule == "RELEASE_DATE_NOT_REPORT_DATE"
    for row in features.values():
        if row.provider_source_candidate == "EIA":
            assert "RELEASE" in row.available_at_rule
    assert features["NQ_SEC_FUNDAMENTALS"].available_at_rule == "SEC_ACCEPTED_TIMESTAMP"


def test_modeling_matrices_do_not_expose_2026_targets():
    for asset in ASSETS:
        matrix = build_minimal_matrix(asset)
        oos = matrix[pd.to_datetime(matrix.observation_time, utc=True).ge(pd.Timestamp("2026-01-01", tz="UTC"))]
        assert not oos.empty
        assert oos[TARGETS].isna().all().all()


def test_frozen_macro_and_nq_inputs_are_unchanged():
    macro = subprocess.check_output(["git", "diff", "--name-only", BASE, "--", "analysis/snapshots/dashboard_baseline_v1", "config/regime_baseline_v2.yaml", "src/regime"], cwd=ROOT, text=True).strip()
    nq = subprocess.check_output(["git", "diff", "--name-only", BASE, "--", "analysis/nq", "src/nq", ":(glob)config/nq_*.yaml"], cwd=ROOT, text=True).strip()
    assert macro == ""
    assert nq == ""


def test_outputs_make_no_forecast_or_trading_claims_and_contain_no_secrets():
    handoff = json.loads((OUTPUT / "part6a_handoff.json").read_text())
    for field in ["feature_selection_performed", "model_competition_performed", "event_predictive_conclusions_generated", "scenario_probabilities_generated", "monthly_expected_values_generated", "trade_recommendations_generated", "benchmark_2026_outcomes_used"]:
        assert handoff[field] is False
    assert handoff["personal_path_violations"] == 0
    assert handoff["secret_violations"] == 0
    assert handoff["lookahead_violations"] == 0
    production = [ROOT / "src/modeling", ROOT / "scripts/run_part6a.py", ROOT / "config/part6_candidate_features_v1.yaml", ROOT / "config/part6_event_registry_v1.yaml", ROOT / "config/part6a_modeling_v1.yaml", ROOT / "analysis/modeling"]
    text = "\n".join(path.read_text(errors="ignore") for root in production for path in ([root] if root.is_file() else root.rglob("*")) if path.is_file())
    assert "/Users/" not in text and "C:\\Users\\" not in text
    assert not any(token in text for token in ["AKIAIOSFODNN7EXAMPLE", "BEGIN PRIVATE KEY", "api_key="])


def test_data_quality_audit_has_explicit_non_deletion_classification():
    from src.modeling.audit import quality_audit
    result = quality_audit(pd.DataFrame({"time": ["2024-01-02", "2024-01-01", "2024-01-01"]}), "time")
    assert result["classification"] == "FLAGGED"
    assert result["duplicate_timestamps"] == 1
    assert result["unsorted_records"] == 1
    assert "silently deleted" in result["reason"]


def test_manifest_references_only_repository_outputs_and_implementation_files():
    manifest = json.loads((OUTPUT / "part6a_manifest.json").read_text())
    entries = manifest["outputs"] + manifest["implementation_sources"]
    assert entries
    for entry in entries:
        path = Path(entry["path"])
        assert not path.is_absolute()
        assert "data/modeling" not in path.as_posix()
        assert "__pycache__" not in path.parts and path.suffix != ".pyc"
        actual = ROOT / path
        assert actual.is_file()
        assert hashlib.sha256(actual.read_bytes()).hexdigest() == entry["sha256"]
        ignored = subprocess.run(["git", "check-ignore", "-q", str(path)], cwd=ROOT).returncode == 0
        assert not ignored


def test_generator_is_deterministic_for_tracked_audit_outputs():
    tracked = sorted(OUTPUT.glob("*")) + [ROOT / "analysis/modeling/PART6A_MODELING_FOUNDATION.md"]
    before = {path.relative_to(ROOT): hashlib.sha256(path.read_bytes()).hexdigest() for path in tracked}
    subprocess.run([str(ROOT / ".venv/bin/python"), "scripts/run_part6a.py"], cwd=ROOT, check=True)
    after = {path.relative_to(ROOT): hashlib.sha256(path.read_bytes()).hexdigest() for path in tracked}
    assert before == after
