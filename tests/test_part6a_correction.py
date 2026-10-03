from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from src.modeling.dataset import build_modeling_matrix, executable_feature_ids
from src.modeling.pit import backward_asof_join
from src.modeling.targets import build_research_targets


ROOT = Path(__file__).resolve().parents[1]
BASE = "552bae4a39cdf9d1c241d5860af643691cca93e2"
OUT = ROOT / "analysis/modeling/part6a"
ASSETS = ("NQ", "GC", "SI", "CL", "NG")
TARGETS = ("target_5d", "target_10d", "target_20d", "target_ME0", "target_ME1", "target_ME2", "target_ME3")


@pytest.fixture(scope="module")
def matrices():
    return {asset: build_modeling_matrix(asset) for asset in ASSETS}


def test_all_five_assets_have_real_non_price_features(matrices):
    for asset, (matrix, lineage) in matrices.items():
        assert len(executable_feature_ids(lineage)) > 0, asset
        assert any(column.startswith("feature__") or column == "regime" for column in lineage.matrix_column)
        assert set(lineage.matrix_column) <= set(matrix.columns)
        assert matrix[list(lineage.matrix_column)].notna().any().all()


def test_every_feature_column_has_tracked_or_deterministic_source_lineage(matrices):
    tracked = set(subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True).splitlines())
    for _, lineage in matrices.values():
        for row in lineage.itertuples(index=False):
            if row.source == "deterministic_calendar":
                continue
            for source in row.source.split("|"):
                assert source in tracked, (row.feature_id, source)
            assert row.non_null_rows > 0
            assert row.available_at_rule


def test_backward_asof_feature_metadata_never_exposes_future_release(matrices):
    for asset, (matrix, lineage) in matrices.items():
        observation = pd.to_datetime(matrix.observation_time, utc=True)
        for row in lineage.itertuples(index=False):
            availability_column = f"{row.matrix_column}__available_at"
            if availability_column not in matrix:
                continue
            available = pd.to_datetime(matrix[availability_column], utc=True)
            used = matrix[row.matrix_column].notna()
            assert available[used].le(observation[used]).all(), (asset, row.feature_id)


def test_no_future_observation_is_backward_filled():
    calendar = pd.DataFrame({"observation_time": pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-04"], utc=True)})
    release = pd.DataFrame({"available_at": pd.to_datetime(["2020-01-03"], utc=True), "value": [1.0]})
    result = backward_asof_join(calendar, release)
    assert result.loc[:1, "value"].isna().all()
    assert result.loc[2, "value"] == 1.0


def test_2026_and_late_2025_outcomes_remain_hidden(matrices):
    for asset, (matrix, _) in matrices.items():
        observations = pd.to_datetime(matrix.observation_time, utc=True)
        assert matrix.loc[observations.ge(pd.Timestamp("2026-01-01", tz="UTC")), list(TARGETS)].isna().all().all(), asset
    sample = pd.DataFrame({
        "date": pd.date_range("2025-11-01", "2026-02-28", freq="B", tz="UTC"),
        "Close": range(1, len(pd.date_range("2025-11-01", "2026-02-28", freq="B", tz="UTC")) + 1),
    })
    targets = build_research_targets(sample)
    for target in TARGETS:
        outcome = pd.to_datetime(targets[f"{target}_session"], utc=True)
        assert targets.loc[outcome.ge(pd.Timestamp("2026-01-01", tz="UTC")), target].isna().all()


def test_fold_coverage_respects_each_features_historical_start():
    coverage = pd.read_csv(OUT / "fold_feature_coverage.csv")
    assert coverage.historical_start_respected.astype(str).str.lower().eq("true").all()
    starts = pd.read_csv(OUT / "matrix_feature_lineage.csv").set_index(["asset", "matrix_column"]).historical_start
    for row in coverage.itertuples(index=False):
        if row.train_non_null:
            validation_year = int(row.fold_id.rsplit("_", 1)[1])
            assert pd.Timestamp(starts[(row.asset, row.matrix_column)]) <= pd.Timestamp(f"{validation_year - 1}-12-31")
    assert coverage.groupby("asset").usable_in_fold.any().to_dict() == {asset: True for asset in ASSETS}


def test_gold_silver_ratio_uses_same_or_earlier_gold_close(matrices):
    matrix, lineage = matrices["SI"]
    silver = pd.read_csv(ROOT / "data/raw/yfinance/SI_F_continuous_aux.csv", encoding="utf-8-sig", usecols=["date", "Close"])
    gold = pd.read_csv(ROOT / "data/raw/yfinance/GC_F_continuous_aux.csv", encoding="utf-8-sig", usecols=["date", "Close"])
    silver["date"] = pd.to_datetime(silver.date, utc=True)
    gold["date"] = pd.to_datetime(gold.date, utc=True)
    expected = pd.merge_asof(silver.sort_values("date"), gold.sort_values("date"), on="date", direction="backward", suffixes=("_si", "_gc"))
    expected["ratio"] = expected.Close_gc / expected.Close_si
    actual = matrix[["observation_time", "feature__si_gold_silver_ratio_raw"]].copy()
    check = actual.merge(expected[["date", "ratio"]], left_on="observation_time", right_on="date", how="left")
    pd.testing.assert_series_equal(check.feature__si_gold_silver_ratio_raw, check.ratio, check_names=False)
    ratio_rows = lineage[lineage.feature_id.eq("SI_GOLD_SILVER_RATIO")]
    assert set(ratio_rows.model_eligibility) == {"RESEARCH_ONLY"}
    assert set(ratio_rows.source_role) == {"HISTORICAL_CONTINUOUS_AUXILIARY"}


def test_blocked_gold_silver_and_weather_features_are_not_materialized(matrices):
    present = set(pd.concat([lineage for _, lineage in matrices.values()]).feature_id)
    assert {"GC_ETF_FLOW", "GC_CENTRAL_BANK_BUYING", "GC_INVENTORY"}.isdisjoint(present)
    assert {"SI_CHINA_INDUSTRIAL_PROXY", "SI_INVENTORY"}.isdisjoint(present)
    assert {"NG_WEATHER_FORECAST", "NG_HDD", "NG_CDD", "NG_FEEDGAS"}.isdisjoint(present)


def test_historical_availability_is_not_conflated_with_executability():
    audit = pd.read_csv(OUT / "executable_feature_matrix_audit.csv").set_index("feature_id")
    for feature_id in ["NG_PRODUCTION", "NG_LNG"]:
        assert bool(audit.loc[feature_id, "historical_data_available"])
        assert not bool(audit.loc[feature_id, "PIT_usable"])
        assert not bool(audit.loc[feature_id, "included_in_matrix"])
        assert audit.loc[feature_id, "reason"] == "HISTORY_EXISTS_BUT_RELEASE_TIMING_NOT_DEFENSIBLE"


def test_cftc_release_lag_and_eia_conservative_timing_are_preserved(matrices):
    for asset, (matrix, lineage) in matrices.items():
        cftc = lineage[lineage.feature_id.eq(f"{asset}_CFTC")].iloc[0]
        reference = pd.to_datetime(matrix[f"{cftc.matrix_column}__reference_date"], utc=True)
        available = pd.to_datetime(matrix[f"{cftc.matrix_column}__available_at"], utc=True)
        used = matrix[cftc.matrix_column].notna()
        assert available[used].gt(reference[used]).all()
    for asset, feature_ids in {"CL": ["CL_COMMERCIAL_CRUDE", "CL_CUSHING", "CL_GASOLINE", "CL_DISTILLATE", "CL_SPR", "CL_PRODUCTION", "CL_REFINERY_UTILIZATION"], "NG": ["NG_STORAGE"]}.items():
        matrix, lineage = matrices[asset]
        for feature_id in feature_ids:
            row = lineage[lineage.feature_id.eq(feature_id)].iloc[0]
            reference = pd.to_datetime(matrix[f"{row.matrix_column}__reference_date"], utc=True)
            available = pd.to_datetime(matrix[f"{row.matrix_column}__available_at"], utc=True)
            used = matrix[row.matrix_column].notna()
            assert available[used].sub(reference[used]).dt.days.eq(7).all()


def test_frozen_macro_and_nq_parts_are_unchanged():
    macro = subprocess.check_output(["git", "diff", "--name-only", BASE, "--", "analysis/snapshots/dashboard_baseline_v1", "config/regime_baseline_v2.yaml", "src/regime"], cwd=ROOT, text=True).strip()
    nq = subprocess.check_output(["git", "diff", "--name-only", BASE, "--", "analysis/nq", "src/nq", ":(glob)config/nq_*.yaml"], cwd=ROOT, text=True).strip()
    assert macro == ""
    assert nq == ""


def test_handoff_separates_registry_from_matrix_and_makes_no_predictions():
    handoff = json.loads((OUT / "part6a_handoff.json").read_text())
    assert handoff["registry_eligibility_distinguished_from_matrix_availability"] is True
    assert all(handoff["real_feature_matrix_ready_by_asset"].values())
    assert all(count > 0 for count in handoff["executable_feature_count_by_asset"].values())
    assert handoff["2026_outcomes_exposed"] is False
    for field in ["feature_selection_performed", "model_competition_performed", "event_predictive_conclusions_generated", "scenario_probabilities_generated", "monthly_expected_values_generated", "trade_recommendations_generated"]:
        assert handoff[field] is False
    assert handoff["personal_path_violations"] == handoff["secret_violations"] == handoff["lookahead_violations"] == 0


def test_deterministic_rerun_is_portable_and_byte_identical():
    test_source = (ROOT / "tests/test_part6a_modeling_foundation.py").read_text()
    assert "sys.executable" in test_source
    assert ".venv" + "/bin/python" not in test_source
    before = {path.relative_to(ROOT): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(OUT.glob("*"))}
    subprocess.run([sys.executable, "scripts/run_part6a.py"], cwd=ROOT, check=True)
    after = {path.relative_to(ROOT): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(OUT.glob("*"))}
    assert before == after
