from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from src.modeling.availability import apply_availability_policy, validate_policy_assignment
from src.modeling.dataset import build_modeling_matrix, executable_feature_ids
from src.modeling.pit import backward_asof_join
from src.modeling.registry import load_feature_registry, load_source_availability_registry
from src.modeling.targets import build_research_targets


ROOT = Path(__file__).resolve().parents[1]
BASE = "9f720fd63b6403b4fd0e75f4a368c77e10438d89"
OUT = ROOT / "analysis/modeling/part6a"
ASSETS = ("NQ", "GC", "SI", "CL", "NG")
TARGETS = ("target_5d", "target_10d", "target_20d", "target_ME0", "target_ME1", "target_ME2", "target_ME3")


@pytest.fixture(scope="module")
def matrices():
    return {asset: build_modeling_matrix(asset) for asset in ASSETS}


def _row(lineage: pd.DataFrame, feature_id: str):
    return lineage.loc[lineage.feature_id.eq(feature_id)].iloc[0]


def _assert_strict_next_session(matrix: pd.DataFrame, lineage: pd.DataFrame, feature_id: str, policy: str):
    row = _row(lineage, feature_id)
    assert row.availability_policy == policy
    reference = pd.to_datetime(matrix[f"{row.matrix_column}__reference_date"], utc=True)
    available = pd.to_datetime(matrix[f"{row.matrix_column}__available_at"], utc=True)
    used = matrix[row.matrix_column].notna()
    assert available[used].gt(reference[used]).all()
    validate_policy_assignment(reference[used], available[used], policy)


@pytest.mark.parametrize("feature_id", ["NQ_DGS2", "NQ_DGS5", "NQ_DGS10", "NQ_DFII10"])
def test_h15_nq_observation_is_not_usable_same_day(matrices, feature_id):
    _assert_strict_next_session(*matrices["NQ"], feature_id, "H15_NEXT_RELEASE_SESSION")


def test_gc_and_si_real_yield_inherit_h15_timing(matrices):
    _assert_strict_next_session(*matrices["GC"], "GC_REAL_YIELD", "H15_NEXT_RELEASE_SESSION")
    _assert_strict_next_session(*matrices["SI"], "SI_REAL_YIELD", "H15_NEXT_RELEASE_SESSION")


def test_dff_spreads_and_hy_oas_are_delayed(matrices):
    _assert_strict_next_session(*matrices["GC"], "GC_FED_RATES", "NEXT_OFFICIAL_SESSION_CONSERVATIVE")
    _assert_strict_next_session(*matrices["NQ"], "NQ_T10Y2Y", "FRED_SPREAD_POST_CLOSE_NEXT_SESSION")
    _assert_strict_next_session(*matrices["NQ"], "NQ_T10YIE", "FRED_SPREAD_POST_CLOSE_NEXT_SESSION")
    _assert_strict_next_session(*matrices["GC"], "GC_INFLATION_EXPECTATIONS", "FRED_SPREAD_POST_CLOSE_NEXT_SESSION")
    _assert_strict_next_session(*matrices["NQ"], "NQ_HY_OAS", "ICE_CLOSE_NEXT_SESSION_CONSERVATIVE")


def test_vix_and_completed_market_closes_are_same_session(matrices):
    nq, nq_lineage = matrices["NQ"]
    vix = _row(nq_lineage, "NQ_VIX")
    assert vix.availability_policy == "CBOE_SAME_SESSION_CLOSE"
    used = nq[vix.matrix_column].notna()
    assert pd.to_datetime(nq.loc[used, f"{vix.matrix_column}__available_at"], utc=True).equals(
        pd.to_datetime(nq.loc[used, f"{vix.matrix_column}__reference_date"], utc=True)
    )
    for asset, feature_ids in {
        "NQ": ["NQ_DXY", "NQ_TECHNICAL"], "GC": ["GC_DXY", "GC_TECHNICAL"],
        "SI": ["SI_DXY", "SI_TECHNICAL", "SI_GOLD_SILVER_RATIO"],
        "CL": ["CL_DXY", "CL_TECHNICAL"], "NG": ["NG_TECHNICAL"],
    }.items():
        matrix, lineage = matrices[asset]
        for feature_id in feature_ids:
            rows = lineage.loc[lineage.feature_id.eq(feature_id)]
            assert set(rows.availability_policy) == {"MARKET_CLOSE_SAME_SESSION"}
            for row in rows.itertuples(index=False):
                present = matrix[row.matrix_column].notna()
                available = pd.to_datetime(matrix.loc[present, f"{row.matrix_column}__available_at"], utc=True)
                reference = pd.to_datetime(matrix.loc[present, f"{row.matrix_column}__reference_date"], utc=True)
                assert available.equals(reference)


def test_cftc_alfred_and_eia_policies_remain_source_specific(matrices):
    for asset, (matrix, lineage) in matrices.items():
        cftc = _row(lineage, f"{asset}_CFTC")
        assert cftc.availability_policy == "CFTC_OFFICIAL_RELEASE"
        reference = pd.to_datetime(matrix[f"{cftc.matrix_column}__reference_date"], utc=True)
        available = pd.to_datetime(matrix[f"{cftc.matrix_column}__available_at"], utc=True)
        used = matrix[cftc.matrix_column].notna()
        assert available[used].gt(reference[used]).all()
        raw = pd.read_csv(ROOT / cftc.source, encoding="utf-8-sig", low_memory=False)
        report_column = "Report_Date_as_YYYY-MM-DD" if "Report_Date_as_YYYY-MM-DD" in raw else "As of Date in Form YYYY-MM-DD"
        official_pairs = set(zip(
            pd.to_datetime(raw[report_column], utc=True, format="mixed"),
            pd.to_datetime(raw.release_date, utc=True),
        ))
        assert set(zip(reference[used], available[used])) <= official_pairs
    for asset, feature_id in [("GC", "GC_INFLATION"), ("SI", "SI_GROWTH"), ("CL", "CL_GROWTH")]:
        matrix, lineage = matrices[asset]
        row = _row(lineage, feature_id)
        assert row.availability_policy == "ALFRED_FIRST_RELEASE"
        raw = pd.read_csv(ROOT / "data/raw/alfred/release_calendar.csv", encoding="utf-8-sig")
        raw = raw.loc[raw.series_id.eq(row.series_id) & raw.is_true_first_release.eq(True)]
        actual_pairs = set(zip(pd.to_datetime(raw.date, utc=True), pd.to_datetime(raw.first_release_date, utc=True)))
        used = matrix[row.matrix_column].notna()
        matrix_pairs = set(zip(
            pd.to_datetime(matrix.loc[used, f"{row.matrix_column}__reference_date"], utc=True),
            pd.to_datetime(matrix.loc[used, f"{row.matrix_column}__available_at"], utc=True),
        ))
        assert matrix_pairs <= actual_pairs
    for asset, feature_ids in {"CL": ["CL_COMMERCIAL_CRUDE", "CL_CUSHING", "CL_GASOLINE", "CL_DISTILLATE", "CL_SPR", "CL_PRODUCTION", "CL_REFINERY_UTILIZATION"], "NG": ["NG_STORAGE"]}.items():
        matrix, lineage = matrices[asset]
        for feature_id in feature_ids:
            row = _row(lineage, feature_id)
            assert row.availability_policy == "EIA_CONSERVATIVE_RELEASE"
            reference = pd.to_datetime(matrix[f"{row.matrix_column}__reference_date"], utc=True)
            available = pd.to_datetime(matrix[f"{row.matrix_column}__available_at"], utc=True)
            used = matrix[row.matrix_column].notna()
            assert available[used].sub(reference[used]).dt.days.eq(7).all()


def test_next_session_policy_handles_weekend_and_federal_holiday():
    references = pd.Series(pd.to_datetime(["2024-06-28", "2024-07-03"], utc=True))
    available = apply_availability_policy(references, "H15_NEXT_RELEASE_SESSION")
    assert list(available) == [pd.Timestamp("2024-07-01", tz="UTC"), pd.Timestamp("2024-07-05", tz="UTC")]


def test_backward_asof_still_rejects_future_information():
    observations = pd.DataFrame({"observation_time": pd.to_datetime(["2024-07-03", "2024-07-05"], utc=True)})
    releases = pd.DataFrame({"available_at": pd.to_datetime(["2024-07-05"], utc=True), "value": [4.0]})
    result = backward_asof_join(observations, releases)
    assert pd.isna(result.loc[0, "value"])
    assert result.loc[1, "value"] == 4.0


def test_every_matrix_feature_obeys_registered_source_policy(matrices):
    registry = load_source_availability_registry()
    audit = pd.read_csv(OUT / "source_availability_policy_audit.csv")
    for asset, (matrix, lineage) in matrices.items():
        assert set(lineage.availability_policy) <= registry["policies"].keys()
        for row in lineage.itertuples(index=False):
            reference_column = f"{row.matrix_column}__reference_date"
            available_column = f"{row.matrix_column}__available_at"
            assert reference_column in matrix and available_column in matrix
            used = matrix[row.matrix_column].notna()
            validate_policy_assignment(matrix.loc[used, reference_column], matrix.loc[used, available_column], row.availability_policy)
            matched = audit.loc[(audit.feature_id == row.feature_id) & (audit.series_id == row.series_id)]
            assert not matched.empty and set(matched.availability_policy) == {row.availability_policy}


def test_target_locks_feature_counts_and_fold_coverage_remain_valid(matrices):
    for asset, (matrix, lineage) in matrices.items():
        observations = pd.to_datetime(matrix.observation_time, utc=True)
        assert matrix.loc[observations.ge(pd.Timestamp("2026-01-01", tz="UTC")), list(TARGETS)].isna().all().all()
        assert executable_feature_ids(lineage)
    sample_dates = pd.date_range("2025-11-01", "2026-02-28", freq="B", tz="UTC")
    targets = build_research_targets(pd.DataFrame({"date": sample_dates, "Close": range(1, len(sample_dates) + 1)}))
    for target in TARGETS:
        outcome = pd.to_datetime(targets[f"{target}_session"], utc=True)
        assert targets.loc[outcome.ge(pd.Timestamp("2026-01-01", tz="UTC")), target].isna().all()
    folds = pd.read_csv(OUT / "fold_feature_coverage.csv")
    assert folds.groupby("asset").usable_in_fold.any().to_dict() == {asset: True for asset in ASSETS}


def test_ratio_research_only_and_blocked_families_remain_blocked(matrices):
    lineage = pd.concat([item[1] for item in matrices.values()])
    ratio = lineage.loc[lineage.feature_id.eq("SI_GOLD_SILVER_RATIO")]
    assert set(ratio.model_eligibility) == {"RESEARCH_ONLY"}
    blocked = {"GC_ETF_FLOW", "GC_CENTRAL_BANK_BUYING", "GC_INVENTORY", "SI_CHINA_INDUSTRIAL_PROXY", "SI_INVENTORY", "NG_WEATHER_FORECAST", "NG_HDD", "NG_CDD", "NG_FEEDGAS"}
    assert blocked.isdisjoint(set(lineage.feature_id))


def test_handoff_prohibitions_and_policy_readiness():
    handoff = json.loads((OUT / "part6a_handoff.json").read_text())
    assert handoff["final_pit_timing_patch"] is True
    assert handoff["source_specific_availability_policy_ready"] is True
    assert handoff["generic_fred_same_day_policy_remaining"] is False
    assert handoff["source_policy_violations"] == handoff["lookahead_violations"] == 0
    assert handoff["2026_outcomes_exposed"] is handoff["late_2025_to_2026_target_leakage"] is False
    for field in ["feature_selection_performed", "model_competition_performed", "event_predictive_conclusions_generated", "scenario_probabilities_generated", "monthly_expected_values_generated", "trade_recommendations_generated"]:
        assert handoff[field] is False


def test_frozen_inputs_portability_and_governance_scans():
    macro = subprocess.check_output(["git", "diff", "--name-only", BASE, "--", "analysis/snapshots/dashboard_baseline_v1", "config/regime_baseline_v2.yaml", "src/regime"], cwd=ROOT, text=True).strip()
    nq = subprocess.check_output(["git", "diff", "--name-only", BASE, "--", "analysis/nq", "src/nq", ":(glob)config/nq_*.yaml"], cwd=ROOT, text=True).strip()
    assert macro == nq == ""
    prior_test = (ROOT / "tests/test_part6a_modeling_foundation.py").read_text()
    assert "sys.executable" in prior_test
    handoff = json.loads((OUT / "part6a_handoff.json").read_text())
    assert handoff["personal_path_violations"] == handoff["secret_violations"] == 0


def test_final_timing_generator_is_byte_deterministic():
    before = {path.relative_to(ROOT): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(OUT.glob("*"))}
    subprocess.run([sys.executable, "scripts/run_part6a.py"], cwd=ROOT, check=True)
    after = {path.relative_to(ROOT): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(OUT.glob("*"))}
    assert before == after
