from datetime import date
import json
from pathlib import Path
import re
import subprocess
import unittest

import numpy as np
import pandas as pd
import yaml

from src.nq.events import normalize_event_metric
from src.nq.live import FAST_MARKET_COLUMNS
from src.nq.market_driver_relationship import (
    CROSS_FEATURE_IDS,
    DEFAULT_CONFIG,
    FIXED_SHARED_FACTOR_CONTROLS,
    PRIMARY_FEATURE_IDS,
    PRIMARY_HORIZONS,
    REQUIRED_HEAD,
    _hac_fit,
    attach_nq_outcomes,
    build_primary_features,
    cross_asset_lead_lag,
    cross_asset_rolling_correlations,
    event_research_outputs,
    load_config,
    primary_relationships,
    robust_prior_only_normalize,
    shared_factor_sensitivity,
)
from src.nq.part2_audit import classify_bls_payload, classify_census_payload
from src.nq.providers.yahoo_live import YahooAuxiliaryProvider


ROOT = Path(__file__).resolve().parents[1]


def normalization_frame(values):
    return pd.DataFrame({
        "information_date": pd.date_range("2020-01-01", periods=len(values), freq="D"),
        "raw_feature_value": values,
    })


class NQPart3Pass2Tests(unittest.TestCase):
    def test_frozen_upstream_and_pass1_architecture_unchanged(self):
        paths = [
            "config/regime_baseline_v2.yaml", "config/regime_operations_v1.yaml",
            "analysis/snapshots/frozen_monthly_regimes_2009_2025.csv",
            "analysis/nq/results/part1", "analysis/nq/results/part2",
            "config/nq_part3_v1.yaml", "analysis/nq/results/part3/pass1/part3_feature_catalog.csv",
            "analysis/nq/results/part3/pass1/part3_cross_asset_catalog.csv",
        ]
        result = subprocess.run(["git", "diff", "--quiet", REQUIRED_HEAD, "--", *paths], cwd=ROOT)
        self.assertEqual(result.returncode, 0)

    def test_exact_primary_family_is_preregistered(self):
        config = load_config()
        self.assertEqual(tuple(item["feature_id"] for item in config["primary_features"]), PRIMARY_FEATURE_IDS)
        self.assertEqual(len(PRIMARY_FEATURE_IDS), 24)

    def test_primary_family_mutation_is_rejected(self):
        config = yaml.safe_load(DEFAULT_CONFIG.read_text())
        config["primary_features"] = config["primary_features"][:-1]
        import tempfile
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "config.yaml"
            path.write_text(yaml.safe_dump(config, sort_keys=False))
            with self.assertRaisesRegex(Exception, "primary feature family"):
                load_config(path)

    def test_only_5d_and_10d_are_primary(self):
        self.assertEqual(PRIMARY_HORIZONS, (5, 10))
        self.assertEqual(tuple(load_config()["price"]["primary_horizons"]), PRIMARY_HORIZONS)

    def test_pit_unclear_features_are_excluded_from_primary(self):
        config = load_config()
        primary_sources = {item["source"] for item in config["primary_features"]}
        self.assertTrue(set(config["pit_unclear_exclusions"]).isdisjoint(primary_sources))

    def test_robust_normalization_is_prior_only_and_future_invariant(self):
        base = normalization_frame([0, 1, 2, 3, 4, 5])
        first = robust_prior_only_normalize(base, minimum_prior_history=4)
        extended = pd.concat([base, normalization_frame([1000]).assign(information_date=pd.Timestamp("2021-01-01"))], ignore_index=True)
        second = robust_prior_only_normalize(extended, minimum_prior_history=4)
        pd.testing.assert_series_equal(first["research_feature_value"], second.iloc[:len(first)]["research_feature_value"], check_names=False)
        self.assertEqual(first.iloc[4]["normalization_history_n"], 4)

    def test_mad_path_and_recorded_center_scale(self):
        result = robust_prior_only_normalize(normalization_frame([0, 1, 2, 3, 4]), minimum_prior_history=4)
        row = result.iloc[4]
        self.assertEqual(row["normalization_scale_method"], "MAD_X_1.4826")
        self.assertAlmostEqual(row["normalization_center"], 1.5)
        self.assertAlmostEqual(row["normalization_scale"], 1.4826)

    def test_iqr_fallback_and_insufficient_variation(self):
        fallback = robust_prior_only_normalize(normalization_frame([0, 0, 0, 1, 1, 2]), minimum_prior_history=5)
        self.assertEqual(fallback.iloc[5]["normalization_scale_method"], "IQR_DIV_1.349_FALLBACK")
        insufficient = robust_prior_only_normalize(normalization_frame([7, 7, 7, 7, 8]), minimum_prior_history=4)
        self.assertEqual(insufficient.iloc[4]["quality_flag"], "INSUFFICIENT_ROBUST_VARIATION")
        self.assertTrue(pd.isna(insufficient.iloc[4]["research_feature_value"]))

    def test_robust_z_is_clipped_at_ten(self):
        result = robust_prior_only_normalize(normalization_frame([0, 1, 2, 3, 1_000_000]), minimum_prior_history=4)
        row = result.iloc[4]
        self.assertGreater(row["unclipped_z"], 10)
        self.assertEqual(row["clipped_z"], 10)
        self.assertTrue(row["normalization_clipped"])

    def test_hac_lag_equals_horizon_and_p_value_is_floored(self):
        x = np.linspace(-2, 2, 600)
        sample = pd.DataFrame({"research_feature_value": x, "forward_return": 0.002 * x})
        fit = _hac_fit(sample, 10)
        self.assertEqual(fit["hac_maxlags"], 10)
        self.assertEqual(fit["p_value"], np.finfo(float).tiny)
        self.assertAlmostEqual(fit["neg_log10_p_value"], -np.log10(np.finfo(float).tiny))

    def test_completed_t_information_enters_strictly_after_t(self):
        feature = {column: np.nan for column in [
            "feature_id", "family", "source", "symbol", "information_date", "raw_feature_value",
            "research_feature_value", "normalization_history_n", "normalization_center", "normalization_scale",
            "normalization_scale_method", "unclipped_z", "clipped_z", "normalization_clipped",
            "prior_quintile", "quality_flag", "source_role", "source_return_roll_suspect",
            "source_volume_roll_suspect", "valid_for_exact_futures_pnl",
        ]}
        feature.update({"feature_id": "dgs2_change_5d", "information_date": pd.Timestamp("2025-12-01"), "research_feature_value": 1.0})
        prices = pd.DataFrame({"date": pd.bdate_range("2025-12-01", periods=25), "Close": np.arange(100, 125)})
        panel = attach_nq_outcomes(pd.DataFrame([feature]), prices, research_end=date(2025, 12, 31), return_suspects=set(), volume_suspects=set())
        self.assertTrue((pd.to_datetime(panel["entry_date"]) > pd.to_datetime(panel["information_date"])).all())

    def test_2026_prices_and_exits_cannot_enter_inference(self):
        feature = {column: np.nan for column in [
            "feature_id", "family", "source", "symbol", "information_date", "raw_feature_value",
            "research_feature_value", "normalization_history_n", "normalization_center", "normalization_scale",
            "normalization_scale_method", "unclipped_z", "clipped_z", "normalization_clipped",
            "prior_quintile", "quality_flag", "source_role", "source_return_roll_suspect",
            "source_volume_roll_suspect", "valid_for_exact_futures_pnl",
        ]}
        feature.update({"feature_id": "dgs2_change_5d", "information_date": pd.Timestamp("2025-12-29"), "research_feature_value": 1.0})
        dates = pd.bdate_range("2025-12-01", "2026-02-01")
        prices = pd.DataFrame({"date": dates, "Close": np.arange(100, 100 + len(dates))})
        panel = attach_nq_outcomes(pd.DataFrame([feature]), prices, research_end=date(2025, 12, 31), return_suspects=set(), volume_suspects=set())
        self.assertFalse(pd.to_datetime(panel["exit_date"], errors="coerce").dt.year.eq(2026).any())

    def test_all_required_cross_assets_are_primary(self):
        self.assertTrue({"gc_return_5d", "si_return_5d", "hg_return_5d", "cl_return_5d", "ng_return_5d"}.issubset(CROSS_FEATURE_IDS))
        self.assertTrue({"es_return_5d", "rty_return_5d", "zn_return_5d", "zt_return_5d", "dxy_return_5d"}.issubset(CROSS_FEATURE_IDS))

    def test_cftc_ambiguous_features_are_not_substituted(self):
        _, coverage = build_primary_features(load_config(), research_start=date(2025, 1, 1), research_end=date(2025, 12, 31))
        cftc = coverage.loc[coverage["feature_id"].str.startswith("cftc_")]
        self.assertTrue(cftc["availability_status"].eq("PRIMARY_UNAVAILABLE").all())
        self.assertTrue(cftc["unavailable_reason"].str.contains("Ambiguous").all())

    def test_global_fdr_only_uses_reliable_primary_rows(self):
        config = load_config()
        dates = pd.date_range("2010-01-01", periods=600, freq="10D")
        panel = pd.DataFrame({
            "feature_id": "dgs2_change_5d", "horizon_days": np.tile([5, 10], 600),
        })
        panel = pd.concat([
            pd.DataFrame({"feature_id": "dgs2_change_5d", "horizon_days": horizon,
                "information_date": dates, "research_feature_value": np.linspace(-2, 2, 600),
                "forward_return": np.linspace(-.01, .01, 600)}) for horizon in PRIMARY_HORIZONS
        ], ignore_index=True)
        coverage = pd.DataFrame([{"feature_id": feature, "availability_status": "AVAILABLE" if feature == "dgs2_change_5d" else "PRIMARY_UNAVAILABLE"} for feature in PRIMARY_FEATURE_IDS])
        relationships, fdr = primary_relationships(panel, coverage, config)
        self.assertEqual(len(relationships), 48)
        self.assertEqual(int(relationships["reliable_sample"].sum()), 2)
        self.assertTrue(relationships.loc[relationships["reliable_sample"], "global_q_value"].notna().all())
        self.assertTrue(fdr["within_family_q_value_diagnostic_only"].all())

    def test_secondary_and_exploratory_labels_cannot_set_primary_significance(self):
        result = cross_asset_lead_lag(load_config(), date(2012, 12, 31))
        self.assertTrue(result["evidence_role"].eq("EXPLORATORY_CROSS_ASSET_FAMILY").all())
        self.assertNotIn("global_fdr_significant", result.columns)

    def test_rolling_correlation_is_trailing_only(self):
        summary, _ = cross_asset_rolling_correlations(load_config(), date(2012, 12, 31))
        self.assertTrue(summary["trailing_data_only"].all())
        self.assertEqual(set(summary["window_days"]), {20, 60, 120})

    def test_shared_factor_controls_are_fixed_without_selection(self):
        self.assertEqual(FIXED_SHARED_FACTOR_CONTROLS, ("dfii10_change_5d", "dxy_return_5d", "es_return_5d"))
        empty = pd.DataFrame(columns=["feature_id", "horizon_days", "information_date", "research_feature_value", "forward_return"])
        rel = pd.DataFrame([{"feature_id": feature, "horizon_days": horizon, "coefficient": np.nan} for feature in PRIMARY_FEATURE_IDS for horizon in PRIMARY_HORIZONS])
        result = shared_factor_sensitivity(empty, rel)
        self.assertFalse(result["automated_feature_selection_performed"].any())
        self.assertTrue(result["evidence_role"].str.contains("NOT_CAUSAL").all())

    def test_yahoo_daily_same_date_is_eod_auxiliary_not_realtime_or_stale(self):
        frame = pd.DataFrame({"Close": [100.0, 101.0]}, index=pd.to_datetime(["2026-10-01", "2026-10-02"]))
        provider = YahooAuxiliaryProvider(poll_seconds=60, downloader=lambda *args, **kwargs: frame)
        quote = provider.poll("GC=F", received_at="2026-10-02T18:00:00Z")
        self.assertEqual(quote["source_role"], "AUXILIARY")
        self.assertEqual(quote["data_mode"], "EOD_AUXILIARY")
        self.assertEqual(quote["freshness_status"], "FRESH_EOD")
        self.assertFalse(quote["is_realtime"])
        self.assertNotEqual(quote["realtime_claim"], "REALTIME_ENTITLED")

    def test_live_schema_remains_provider_neutral(self):
        for field in ("event_time", "received_at", "provider", "entitlement_status", "observed_delay_seconds", "freshness_status", "source_role"):
            self.assertIn(field, FAST_MARKET_COLUMNS)

    def test_bls_and_census_failures_are_classified_honestly(self):
        self.assertEqual(classify_bls_payload({"status": "REQUEST_FAILED", "message": ["invalid request"]}), "REQUEST_FAILED")
        self.assertEqual(classify_bls_payload({"status": "REQUEST_FAILED", "message": ["daily threshold exceeded"]}), "RATE_LIMITED")
        self.assertEqual(classify_census_payload({"error": "unknown variable"}), "REQUEST_FAILED")
        self.assertEqual(classify_census_payload({"error": "invalid key"}), "AUTH_FAILED")

    def test_consensus_null_means_no_surprise(self):
        metric = normalize_event_metric(event_id="e", metric_name="CPI", unit="index", source="BLS", available_at="2025-01-01", actual=310, consensus=309, consensus_approved=False)
        self.assertIsNone(metric["consensus"])
        self.assertIsNone(metric["raw_surprise"])

    def test_date_only_events_do_not_create_same_day_reactions(self):
        _, reactions, status = event_research_outputs(load_config())
        self.assertTrue(reactions.empty)
        self.assertIn("DEFERRED_RELEASE_TIMESTAMP_UNAVAILABLE", set(status["status"]))

    def test_historical_breadth_and_prohibited_outputs_remain_blocked(self):
        config = load_config()
        self.assertTrue(all(not value for value in config["scope"].values()))
        pass1 = pd.read_csv(ROOT / "analysis/nq/results/part3/pass1/part3_breadth_status.csv")
        historical = pass1.loc[pass1["dataset"].eq("historical_ndx_breadth")].iloc[0]
        self.assertEqual(historical["status"], "DEFERRED_SURVIVORSHIP_RISK")
        self.assertFalse(historical["historical_research_allowed"])

    def test_generated_outputs_retain_safety_contracts_and_no_secret_assignments(self):
        output_dir = ROOT / "analysis/nq/results/part3/pass2"
        handoff = json.loads((output_dir / "part3_pass2_handoff.json").read_text())
        self.assertFalse(handoff["valid_for_exact_futures_pnl"])
        self.assertTrue(handoff["roll_sensitivity_warnings"])
        self.assertFalse(handoff["scenario_generated"])
        self.assertFalse(handoff["directional_recommendation_generated"])
        self.assertFalse(handoff["trading_strategy_generated"])
        self.assertFalse(handoff["composite_market_driver_score_generated"])

        assignment = re.compile(r"(?i)(api[_-]?key|authorization|bearer)\s*[:=]\s*[^,\s\"']+")
        for path in list(output_dir.glob("*")) + [ROOT / "analysis/nq/research/PART3_MARKET_DRIVER_NQ_RESEARCH.md"]:
            if path.is_file():
                self.assertIsNone(assignment.search(path.read_text()), path.name)


if __name__ == "__main__":
    unittest.main()
