import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

import numpy as np
import pandas as pd
import yaml

from src.market.options import ASSUMPTION_DEPENDENT_FEATURES, validate_futures_option_identity
from src.market.technical import (
    confirmed_swings,
    detect_candlesticks,
    head_shoulders_candidates,
    objective_fibonacci,
    support_resistance_candidates,
    trendline_candidates,
)
from src.nq.market_driver_relationship import P_VALUE_FLOOR, _hac_fit, robust_prior_only_normalize
from src.nq.technical_relationship import (
    DEFAULT_CONFIG,
    FROZEN_PATHS,
    PRIMARY_FEATURE_IDS,
    PRIMARY_HORIZONS,
    REQUIRED_HEAD,
    attach_outcomes,
    breakout_summary,
    chart_pattern_summary,
    load_config,
    nonoverlap_sensitivity,
    options_history_audit,
    options_preregistration,
    primary_relationships,
    roll_sensitivity,
    secondary_horizon_summary,
    state_transition_summary,
    weekly_thinned_sensitivity,
)


ROOT = Path(__file__).resolve().parents[1]


def price_bars(start="2025-11-03", count=45):
    timestamps = pd.bdate_range(start, periods=count, tz="UTC")
    close = 100 + np.arange(count, dtype=float)
    return pd.DataFrame({
        "timestamp": timestamps, "Open": close - .2, "High": close + 1, "Low": close - 1,
        "Close": close, "Volume": 1000, "asset": "NQ", "symbol": "NQ=F", "contract": "CONTINUOUS",
        "provider": "TEST", "source_role": "HISTORICAL_CONTINUOUS_AUXILIARY", "adjustment_method": "TEST",
        "continuous_or_actual_contract": "HISTORICAL_CONTINUOUS_AUXILIARY", "freshness_status": "EOD_AUXILIARY",
    })


def normalization_frame(values):
    return pd.DataFrame({"information_date": pd.date_range("2020-01-01", periods=len(values)), "raw_feature_value": values})


def relationship_stub(value=0.001):
    return pd.DataFrame([
        {"feature_id": feature, "horizon_days": horizon, "coefficient": value}
        for feature in PRIMARY_FEATURE_IDS for horizon in PRIMARY_HORIZONS
    ])


class NQPart4Pass2FamilyTimingTests(unittest.TestCase):
    def test_frozen_upstream_is_unchanged(self):
        result = subprocess.run(["git", "diff", "--quiet", REQUIRED_HEAD, "--", *FROZEN_PATHS], cwd=ROOT)
        self.assertEqual(result.returncode, 0)

    def test_exact_primary_family_and_horizons_are_frozen(self):
        config = load_config()
        self.assertEqual(tuple(item["feature_id"] for item in config["primary_features"]), PRIMARY_FEATURE_IDS)
        self.assertEqual(PRIMARY_HORIZONS, (5, 10, 20))
        self.assertEqual(len(PRIMARY_FEATURE_IDS) * len(PRIMARY_HORIZONS), 45)

    def test_primary_family_mutation_is_rejected(self):
        config = yaml.safe_load(DEFAULT_CONFIG.read_text())
        config["primary_features"] = config["primary_features"][:-1]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.yaml"
            path.write_text(yaml.safe_dump(config, sort_keys=False))
            with self.assertRaisesRegex(Exception, "primary technical family"):
                load_config(path)

    def test_completed_daily_bar_enters_strictly_after_t(self):
        config = load_config()
        bars = price_bars()
        signal = pd.DataFrame([{"signal_date": bars.iloc[3]["timestamp"], "research_feature_value": 1.0}])
        result = attach_outcomes(signal, bars, config)
        self.assertTrue((pd.to_datetime(result["entry_date"], utc=True) > pd.to_datetime(result["signal_date"], utc=True)).all())
        self.assertEqual(result.iloc[0]["entry_date"], bars.iloc[4]["timestamp"])

    def test_completed_weekly_bar_enters_after_week_completion(self):
        config = load_config()
        bars = price_bars(start="2025-10-27")
        friday = bars.loc[bars["timestamp"].dt.weekday.eq(4), "timestamp"].iloc[0]
        result = attach_outcomes(pd.DataFrame([{"signal_date": friday}]), bars, config)
        self.assertTrue((pd.to_datetime(result["entry_date"], utc=True) > friday).all())

    def test_2026_outcomes_are_excluded(self):
        config = load_config()
        bars = price_bars(start="2025-12-01", count=50)
        result = attach_outcomes(pd.DataFrame([{"signal_date": pd.Timestamp("2025-12-29", tz="UTC")}]), bars, config)
        exits = pd.to_datetime(result["exit_date"], errors="coerce", utc=True)
        self.assertFalse(exits.dt.year.eq(2026).any())

    def test_pivot_and_support_unavailable_before_confirmation(self):
        frame = price_bars(count=8)
        frame.loc[:, "High"] = [2, 3, 4, 10, 5, 4, 3, 2]
        frame.loc[:, "Low"] = 1
        frame.loc[:, "Open"] = 1.5
        frame.loc[:, "Close"] = 1.5
        swings = confirmed_swings(frame, left_bars=3, right_bars=2)
        pivot = swings.loc[swings["pivot_type"].eq("SWING_HIGH")].iloc[0]
        self.assertGreater(pivot["confirmation_date"], pivot["pivot_date"])
        before = support_resistance_candidates(swings, as_of=pivot["confirmation_date"] - pd.Timedelta(days=1))
        self.assertFalse(before["pivot_date"].eq(pivot["pivot_date"]).any())

    def test_fibonacci_and_trendline_reject_unconfirmed_anchors(self):
        swings = pd.DataFrame([
            {"pivot_type": "SWING_LOW", "pivot_date": pd.Timestamp("2025-01-02", tz="UTC"), "confirmation_date": pd.Timestamp("2025-01-06", tz="UTC"), "price": 90},
            {"pivot_type": "SWING_HIGH", "pivot_date": pd.Timestamp("2025-01-07", tz="UTC"), "confirmation_date": pd.Timestamp("2025-01-15", tz="UTC"), "price": 110},
        ])
        fib = objective_fibonacci(swings, as_of="2025-01-10")
        self.assertEqual(fib["status"], "INSUFFICIENT_CONFIRMED_SWINGS")
        lines = trendline_candidates(price_bars(start="2025-01-01", count=20), swings, as_of="2025-01-10")
        self.assertTrue(lines.empty)

    def test_head_shoulders_known_from_right_shoulder_confirmation(self):
        frame = price_bars(start="2025-01-01", count=15)
        frame.loc[:, "High"] = 130
        frame.loc[:, "Low"] = 80
        frame.loc[:, "Open"] = 100
        frame.loc[:, "Close"] = 100
        types = ["SWING_HIGH", "SWING_LOW", "SWING_HIGH", "SWING_LOW", "SWING_HIGH"]
        prices = [110, 90, 120, 92, 108]
        pivots = [1, 3, 5, 7, 9]
        confirmations = [2, 4, 6, 8, 11]
        swings = pd.DataFrame([
            {"pivot_type": kind, "pivot_date": frame.iloc[pivot]["timestamp"], "confirmation_date": frame.iloc[confirmation]["timestamp"], "price": price}
            for kind, price, pivot, confirmation in zip(types, prices, pivots, confirmations)
        ])
        result = head_shoulders_candidates(frame, swings)
        self.assertEqual(result.iloc[0]["known_from"], swings.iloc[4]["confirmation_date"])
        self.assertGreater(result.iloc[0]["known_from"], result.iloc[0]["right_shoulder_date"])


class NQPart4Pass2NormalizationInferenceTests(unittest.TestCase):
    def test_prior_median_mad_and_future_invariance(self):
        base = normalization_frame([0, 1, 2, 3, 4, 5])
        first = robust_prior_only_normalize(base, minimum_prior_history=4)
        extended = pd.concat([base, normalization_frame([1000]).assign(information_date=pd.Timestamp("2030-01-01"))], ignore_index=True)
        second = robust_prior_only_normalize(extended, minimum_prior_history=4)
        self.assertAlmostEqual(first.iloc[4]["normalization_center"], 1.5)
        self.assertEqual(first.iloc[4]["normalization_scale_method"], "MAD_X_1.4826")
        pd.testing.assert_series_equal(first["research_feature_value"], second.iloc[:len(first)]["research_feature_value"], check_names=False)

    def test_iqr_fallback_scale_floor_and_clipping(self):
        fallback = robust_prior_only_normalize(normalization_frame([0, 0, 0, 1, 1, 2]), minimum_prior_history=5)
        self.assertEqual(fallback.iloc[5]["normalization_scale_method"], "IQR_DIV_1.349_FALLBACK")
        constant = robust_prior_only_normalize(normalization_frame([7, 7, 7, 7, 8]), minimum_prior_history=4)
        self.assertEqual(constant.iloc[4]["quality_flag"], "INSUFFICIENT_ROBUST_VARIATION")
        clipped = robust_prior_only_normalize(normalization_frame([0, 1, 2, 3, 1_000_000]), minimum_prior_history=4)
        self.assertEqual(clipped.iloc[4]["research_feature_value"], 10)

    def test_hac_lag_and_p_value_floor(self):
        x = np.linspace(-2, 2, 600)
        fit = _hac_fit(pd.DataFrame({"research_feature_value": x, "forward_return": x * .01}), 20)
        self.assertEqual(fit["hac_maxlags"], 20)
        self.assertEqual(fit["p_value"], P_VALUE_FLOOR)
        self.assertAlmostEqual(fit["neg_log10_p_value"], -np.log10(P_VALUE_FLOOR))

    def test_global_fdr_uses_all_and_only_reliable_primary_tests(self):
        config = load_config()
        dates = pd.date_range("2010-01-01", periods=600, freq="10D", tz="UTC")
        panel = pd.concat([
            pd.DataFrame({
                "feature_id": PRIMARY_FEATURE_IDS[0], "horizon_days": horizon, "signal_date": dates,
                "research_feature_value": np.linspace(-2, 2, 600), "forward_return": np.linspace(-.02, .02, 600),
            }) for horizon in PRIMARY_HORIZONS
        ], ignore_index=True)
        result = primary_relationships(panel, config)
        self.assertEqual(len(result), 45)
        self.assertEqual(int(result["reliable_sample"].sum()), 3)
        self.assertTrue(result.loc[result["reliable_sample"], "global_q_value"].notna().all())
        self.assertFalse(result.loc[~result["reliable_sample"], "global_fdr_significant"].any())

    def test_secondary_horizons_are_not_primary_significance_eligible(self):
        panel = pd.DataFrame({
            "feature_id": np.repeat(PRIMARY_FEATURE_IDS[0], 20), "horizon_days": np.tile([1, 3], 10),
            "research_feature_value": np.arange(20), "forward_return": np.arange(20) / 100,
        })
        result = secondary_horizon_summary(panel)
        self.assertEqual(set(result["horizon_days"]), {1, 3})
        self.assertFalse(result["primary_significance_eligible"].any())
        self.assertTrue(result["evidence_role"].eq("SECONDARY_DIAGNOSTIC").all())


class NQPart4Pass2SensitivityStateTests(unittest.TestCase):
    def _panel(self):
        dates = pd.bdate_range("2015-01-01", periods=80, tz="UTC")
        return pd.DataFrame({
            "feature_id": PRIMARY_FEATURE_IDS[0], "horizon_days": 5, "signal_date": dates,
            "entry_position": np.arange(80), "research_feature_value": np.linspace(-2, 2, 80),
            "forward_return": np.linspace(-.01, .02, 80), "return_roll_suspect": [False] * 70 + [True] * 10,
            "volume_roll_suspect": [False] * 60 + [True] * 20,
        })

    def test_fixed_start_nonoverlap_has_no_offset_search(self):
        result = nonoverlap_sensitivity(self._panel(), relationship_stub())
        row = result.loc[result["feature_id"].eq(PRIMARY_FEATURE_IDS[0]) & result["horizon_days"].eq(5)].iloc[0]
        self.assertEqual(row["fixed_start_offset"], 0)
        self.assertFalse(row["offset_search_performed"])
        self.assertEqual(row["n"], 16)

    def test_weekly_thinning_is_deterministic(self):
        result = weekly_thinned_sensitivity(self._panel(), relationship_stub())
        row = result.loc[result["feature_id"].eq(PRIMARY_FEATURE_IDS[0]) & result["horizon_days"].eq(5)].iloc[0]
        self.assertEqual(row["weekly_rule"], "LAST_COMPLETED_TRADING_SESSION_OF_W_FRI_WEEK")
        self.assertFalse(row["weekday_search_performed"])

    def test_roll_suspect_exclusions_reduce_sample(self):
        result = roll_sensitivity(self._panel(), relationship_stub(), load_config())
        rows = result.loc[result["feature_id"].eq(PRIMARY_FEATURE_IDS[0]) & result["horizon_days"].eq(5)].set_index("sample")
        self.assertLess(rows.loc["EXCLUDE_RETURN_SUSPECTS", "n"], rows.loc["ALL", "n"])
        self.assertLess(rows.loc["EXCLUDE_RETURN_OR_VOLUME_SUSPECTS", "n"], rows.loc["EXCLUDE_RETURN_SUSPECTS", "n"])

    def test_trend_transitions_are_separate_from_persistent_states(self):
        panel = pd.DataFrame({
            "horizon_days": [5] * 4, "trend_state": ["RANGE", "RANGE", "TREND_UP", "TREND_UP"],
            "trend_transition": ["ENTER_RANGE", "NO_STATE_CHANGE", "ENTER_TREND_UP", "NO_STATE_CHANGE"],
            "forward_return": [.01, .02, .03, -.01],
        })
        result = state_transition_summary(panel)
        self.assertEqual(set(result["sample_type"]), {"ALL_ELIGIBLE_DAILY_OBSERVATIONS_PERSISTENCE_WARNING", "STATE_TRANSITION_EVENTS_ONLY"})

    def test_breakouts_are_counted_as_transition_events(self):
        panel = pd.DataFrame({
            "breakout_event": ["NO_EVENT", "NO_BREAK_TO_BREAKOUT", "NO_BREAK_TO_BREAKDOWN"],
            "horizon_days": [5, 5, 5], "forward_return": [0, .02, -.03],
            "maximum_adverse_excursion": [0, -.01, -.04], "maximum_favorable_excursion": [0, .03, .01],
        })
        result = breakout_summary(panel)
        self.assertEqual(set(result["event"]), {"NO_BREAK_TO_BREAKOUT", "NO_BREAK_TO_BREAKDOWN"})

    def test_deterministic_candles_are_reused(self):
        frame = pd.DataFrame({
            "timestamp": pd.date_range("2025-01-01", periods=2, tz="UTC"),
            "Open": [101, 99.5], "High": [101.2, 101.7], "Low": [99.8, 99.3], "Close": [100, 101.5], "Volume": 100,
        })
        self.assertTrue(detect_candlesticks(frame).iloc[1]["bullish_engulfing"])

    def test_sparse_head_shoulders_fails_honestly(self):
        result = chart_pattern_summary({"chart_patterns": pd.DataFrame(columns=["pattern"])})
        self.assertTrue(result["research_status"].eq("INSUFFICIENT_SAMPLE").all())
        self.assertFalse(result["geometry_threshold_relaxed"].any())

    def test_exploratory_pattern_family_is_separate(self):
        result = pd.read_csv(ROOT / "analysis/nq/results/part4/pass2/technical_candlestick_event_summary.csv")
        self.assertTrue(result["evidence_role"].eq("EXPLORATORY_PATTERN_FAMILY").all())
        primary = pd.read_csv(ROOT / "analysis/nq/results/part4/pass2/technical_primary_relationship_summary.csv")
        self.assertTrue(primary["evidence_role"].eq("PRIMARY_CONFIRMATORY").all())


class NQPart4Pass2MonthlyCurrentOptionsTests(unittest.TestCase):
    def test_monthly_horizon_is_labeled_without_forecast(self):
        config = load_config()
        self.assertEqual(config["price"]["horizon_roles"][20], "MONTHLY_APPROXIMATION_HORIZON")
        handoff = json.loads((ROOT / "analysis/nq/results/part4/pass2/part4_pass2_handoff.json").read_text())
        self.assertEqual(handoff["monthly_approximation_horizon"], 20)
        self.assertFalse(handoff["monthly_forecast_generated"])

    def test_stale_snapshot_is_not_labeled_live(self):
        status = json.loads((ROOT / "analysis/nq/results/part4/pass2/technical_current_operational_status.json").read_text())
        self.assertEqual(status["source_max_timestamp"], "2026-09-18T00:00:00+00:00")
        self.assertEqual(status["freshness_status"], "STALE")
        self.assertFalse(status["live_current_claim"])

    def test_option_history_is_audited_before_research(self):
        audit = options_history_audit(load_config())
        self.assertEqual(set(audit["asset"]), {"NQ", "GC", "SI", "CL", "NG"})
        self.assertTrue(audit["history_status"].eq("DEFERRED_LICENSE_REQUIRED").all())
        self.assertFalse(audit["empirical_research_allowed"].any())
        self.assertEqual(int(audit["chain_rows"].sum()), 0)

    def test_options_contract_is_first_class_and_unvalidated(self):
        contract = options_preregistration(load_config())
        self.assertEqual(len(contract), 13)
        self.assertTrue(contract["research_status"].eq("CANDIDATE_UNVALIDATED").all())
        self.assertTrue(contract["asset_models"].eq("NQ|GC|SI|CL|NG").all())
        self.assertFalse(contract["model_weight_assigned"].any())
        self.assertTrue(set(ASSUMPTION_DEPENDENT_FEATURES).isdisjoint(contract["feature_id"]))

    def test_etf_index_substitutes_are_rejected(self):
        for asset, symbol in (("NQ", "QQQ"), ("NQ", "NDX"), ("GC", "GLD"), ("SI", "SLV"), ("CL", "USO"), ("NG", "UNG")):
            with self.assertRaises(ValueError):
                validate_futures_option_identity(asset, symbol)

    def test_archive_is_gitignored(self):
        result = subprocess.run(["git", "check-ignore", "-q", "data/update_cache/options/NQ/mock.csv"], cwd=ROOT)
        self.assertEqual(result.returncode, 0)

    def test_expected_move_contract_is_dispersion_not_direction(self):
        contract = options_preregistration(load_config()).set_index("feature_id")
        self.assertEqual(contract.loc["implied_expected_move", "interpretation"], "IMPLIED_DISPERSION_NOT_DIRECTIONAL_MEAN")

    def test_scope_outputs_and_secrets_remain_blocked(self):
        handoff = json.loads((ROOT / "analysis/nq/results/part4/pass2/part4_pass2_handoff.json").read_text())
        self.assertFalse(handoff["2026_outcomes_included"])
        for key in ("technical_score_generated", "options_score_generated", "scenario_generated", "directional_recommendation_generated", "trade_plan_generated", "monthly_forecast_generated", "options_empirical_research_performed"):
            self.assertFalse(handoff[key])
        assignment = re.compile(r"(?i)(api[_-]?key|password|authorization|bearer)\s*[:=]\s*[^,\s\"']+")
        paths = list((ROOT / "analysis/nq/results/part4/pass2").glob("*")) + [ROOT / "analysis/nq/research/PART4_TECHNICAL_OPTIONS_RESEARCH.md"]
        for path in paths:
            if path.is_file():
                self.assertIsNone(assignment.search(path.read_text(encoding="utf-8")), path.name)


if __name__ == "__main__":
    unittest.main()
