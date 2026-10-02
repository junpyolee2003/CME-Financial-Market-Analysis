from datetime import date
import json
from pathlib import Path
import re
import subprocess
import unittest

import numpy as np
import pandas as pd

from src.market.options import (
    ASSUMPTION_DEPENDENT_FEATURES,
    CQGOptionsProvider,
    RAW_CHAIN_FIELDS,
    archive_path,
    atm_iv,
    classify_iv_term_structure,
    derive_options_features,
    expected_move,
    expiry_summary,
    multi_asset_options_registry,
    normalize_chain,
    options_activity,
    skew_25_delta,
    strike_concentration,
    validate_futures_option_identity,
)
from src.market.technical import (
    TechnicalEngine,
    calculate_indicators,
    calculate_technical_features,
    confirmed_swings,
    detect_candlesticks,
    fibonacci_retracements,
    resample_bars,
    support_resistance_candidates,
    trendline_candidates,
)
from src.nq.part4 import FROZEN_PATHS, load_config


ROOT = Path(__file__).resolve().parents[1]
REQUIRED_HEAD = "1d40d83052b5adf260b1f6d471c1adeb6445834b"


def bars(count=300, asset="TEST", symbol="XX=F"):
    index = pd.bdate_range("2024-01-01", periods=count, tz="UTC")
    close = 100 + np.arange(count) * 0.1 + np.sin(np.arange(count) / 7)
    return pd.DataFrame({
        "asset": asset, "symbol": symbol, "contract": "CONTINUOUS", "timestamp": index,
        "Open": close - 0.1, "High": close + 0.7, "Low": close - 0.8, "Close": close,
        "Volume": 1000 + np.arange(count), "provider": "TEST", "source_role": "HISTORICAL_CONTINUOUS_AUXILIARY",
        "adjustment_method": "TEST", "continuous_or_actual_contract": "HISTORICAL_CONTINUOUS_AUXILIARY",
        "freshness_status": "EOD_AUXILIARY",
    })


def chain():
    rows = []
    for expiry, dte, iv_add in (("2026-11-20", 30, 0.0), ("2026-12-18", 58, 0.03)):
        for option_type, strike, iv, delta, volume, oi in (
            ("C", 95, .23, .70, 40, 100), ("C", 100, .21, .50, 80, 300), ("C", 105, .20, .25, 20, 150),
            ("P", 95, .24, -.25, 60, 200), ("P", 100, .22, -.50, 120, 400), ("P", 105, .25, -.70, 30, 250),
        ):
            rows.append({
                "asset": "NQ", "underlying_symbol": "NQ", "underlying_contract": "NQZ6", "underlying_price": 101,
                "option_symbol": f"NQ-{expiry}-{option_type}-{strike}", "option_expiry": expiry, "days_to_expiry": dte,
                "option_type": option_type, "strike": strike, "event_time": "2026-10-21T15:00:00Z",
                "received_at": "2026-10-21T15:00:01Z", "bid": 2.0, "ask": 2.1, "last": 2.05,
                "settlement": 2.0, "volume": volume, "open_interest": oi, "open_interest_change": None,
                "implied_volatility": iv + iv_add, "delta": delta, "gamma": .01, "vega": .1, "theta": -.02, "rho": .01,
                "provider": "MOCK_CQG", "source_role": "TEST", "source_tier": "LICENSED", "is_realtime": True,
                "declared_delay_seconds": 0, "observed_delay_seconds": 1, "freshness_status": "FRESH", "entitlement_status": "ENTITLED",
            })
    return pd.DataFrame(rows)


class NQPart4Pass1TechnicalTests(unittest.TestCase):
    def test_moving_averages(self):
        frame = bars(210)
        result = calculate_indicators(frame)
        self.assertAlmostEqual(result.iloc[-1]["MA5"], frame["Close"].tail(5).mean())
        self.assertAlmostEqual(result.iloc[-1]["MA200"], frame["Close"].tail(200).mean())

    def test_rsi_macd_and_bollinger(self):
        frame = bars(100)
        result = calculate_indicators(frame)
        self.assertTrue(0 <= result.iloc[-1]["RSI14"] <= 100)
        self.assertAlmostEqual(result.iloc[-1]["MACD"], result.iloc[-1]["EMA12"] - result.iloc[-1]["EMA26"])
        self.assertAlmostEqual(result.iloc[-1]["MACD_histogram"], result.iloc[-1]["MACD"] - result.iloc[-1]["MACD_signal"])
        self.assertGreater(result.iloc[-1]["BB_upper"], result.iloc[-1]["BB_middle"])
        self.assertLess(result.iloc[-1]["BB_lower"], result.iloc[-1]["BB_middle"])

    def test_atr_and_realized_volatility(self):
        result = calculate_indicators(bars(100))
        self.assertGreater(result.iloc[-1]["ATR14"], 0)
        self.assertAlmostEqual(result.iloc[-1]["ATR_pct"], result.iloc[-1]["ATR14"] / result.iloc[-1]["Close"])
        self.assertGreater(result.iloc[-1]["realized_vol_20d"], 0)

    def test_swing_confirmation_has_no_lookahead(self):
        frame = bars(7)
        frame.loc[:, "High"] = [1, 2, 3, 10, 4, 3, 2]
        frame.loc[:, "Low"] = 0
        frame.loc[:, "Open"] = 1
        frame.loc[:, "Close"] = 1
        self.assertTrue(confirmed_swings(frame.iloc[:5], left_bars=3, right_bars=2).empty)
        swings = confirmed_swings(frame, left_bars=3, right_bars=2)
        high = swings.loc[swings["pivot_type"].eq("SWING_HIGH")].iloc[0]
        self.assertEqual(high["pivot_date"], frame.iloc[3]["timestamp"])
        self.assertEqual(high["confirmation_date"], frame.iloc[5]["timestamp"])
        self.assertGreater(high["confirmation_date"], high["pivot_date"])

    def test_objective_support_resistance_excludes_unconfirmed(self):
        swings = pd.DataFrame([
            {"pivot_type": "SWING_LOW", "pivot_date": "2026-01-01", "confirmation_date": "2026-01-04", "price": 90},
            {"pivot_type": "SWING_HIGH", "pivot_date": "2026-01-05", "confirmation_date": "2026-01-10", "price": 110},
        ])
        result = support_resistance_candidates(swings, as_of="2026-01-06")
        self.assertEqual(result["structure_type"].tolist(), ["SUPPORT_CANDIDATE"])

    def test_fibonacci_and_trendline_metadata_respect_confirmation(self):
        anchors = [
            {"pivot_type": "SWING_LOW", "pivot_date": pd.Timestamp("2026-01-02", tz="UTC"), "confirmation_date": pd.Timestamp("2026-01-04", tz="UTC"), "price": 10.0},
            {"pivot_type": "SWING_LOW", "pivot_date": pd.Timestamp("2026-01-05", tz="UTC"), "confirmation_date": pd.Timestamp("2026-01-07", tz="UTC"), "price": 12.0},
        ]
        fib = fibonacci_retracements(anchors[0], {**anchors[1], "pivot_type": "SWING_HIGH"})
        self.assertEqual(fib["known_from"], str(anchors[1]["confirmation_date"]))
        frame = bars(8)
        frame["timestamp"] = pd.date_range("2026-01-01", periods=8, tz="UTC")
        frame.loc[:, ["Open", "Close"]] = 15.0
        frame.loc[:, "High"] = 16.0
        frame.loc[:, "Low"] = 9.0
        frame.loc[5, ["Open", "Close"]] = 10.0  # Before second-anchor confirmation; cannot break a not-yet-known line.
        lines = trendline_candidates(frame, pd.DataFrame(anchors), as_of="2026-01-08")
        self.assertTrue(lines.iloc[0]["valid"])
        self.assertTrue(pd.isna(lines.iloc[0]["break_date"]))

    def test_candlestick_definitions_are_deterministic(self):
        frame = pd.DataFrame({
            "timestamp": pd.date_range("2026-01-01", periods=6, tz="UTC"),
            "Open": [100, 100, 100, 100.5, 101, 99.5], "High": [101, 100.7, 102, 102, 101.2, 101.7],
            "Low": [99, 98, 99.8, 99.8, 99.8, 99.3], "Close": [100.05, 100.5, 100.5, 100, 100, 101.5],
            "Volume": 100,
        })
        result = detect_candlesticks(frame)
        self.assertTrue(result.iloc[0]["doji"])
        self.assertTrue(result.iloc[1]["hammer"])
        self.assertTrue(result.iloc[2]["inverted_hammer"])
        self.assertTrue(result.iloc[3]["shooting_star"])
        self.assertTrue(result.iloc[5]["bullish_engulfing"])

    def test_weekly_resampling(self):
        frame = bars(10)
        weekly = resample_bars(frame, "1W")
        self.assertEqual(len(weekly), 2)
        self.assertEqual(weekly.iloc[0]["Open"], frame.iloc[0]["Open"])
        self.assertEqual(weekly.iloc[0]["Close"], frame.iloc[4]["Close"])
        self.assertEqual(weekly.iloc[0]["Volume"], frame.iloc[:5]["Volume"].sum())

    def test_common_engine_is_generic_and_nq_independent(self):
        result = calculate_technical_features(bars(asset="GC", symbol="GC=F"))
        self.assertEqual(result["indicators"].iloc[-1]["asset"], "GC")
        self.assertIn(result["indicators"].iloc[-1]["trend_state"], {"TREND_UP", "TREND_DOWN", "RANGE", "TRANSITION", "UNKNOWN"})

    def test_incremental_interface_updates_only_requested_key(self):
        engine = TechnicalEngine()
        frame = bars(210, asset="GC", symbol="GC=F")
        engine.seed("GC", "1D", frame)
        new = frame.iloc[-1].to_dict()
        new["timestamp"] = frame.iloc[-1]["timestamp"] + pd.Timedelta(days=1)
        new["Close"] += 1
        new["High"] += 1
        updated = engine.new_bar("GC", "1D", new)
        self.assertEqual(len(updated["bars"]), 211)
        self.assertIsNone(engine.state("NQ", "1D"))


class NQPart4Pass1OptionsTests(unittest.TestCase):
    def test_required_schema_and_timestamps(self):
        result = normalize_chain(chain())
        self.assertEqual(tuple(result.columns), RAW_CHAIN_FIELDS)
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(result["event_time"]))
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(result["received_at"]))

    def test_put_call_ratios(self):
        result = options_activity(chain())
        self.assertAlmostEqual(result["put_call_volume_ratio"], 210 / 140)
        self.assertAlmostEqual(result["put_call_oi_ratio"], 850 / 550)

    def test_atm_iv_and_25_delta_skew(self):
        self.assertAlmostEqual(atm_iv(chain()), (.21 + .22) / 2)
        result = skew_25_delta(chain())
        self.assertAlmostEqual(result["put_iv_25d"], .24)
        self.assertAlmostEqual(result["call_iv_25d"], .20)
        self.assertAlmostEqual(result["skew_25d"], .04)

    def test_expected_move_is_dispersion_formula(self):
        self.assertAlmostEqual(expected_move(100, .20, 365), 20)
        self.assertIsNone(expected_move(100, None, 30))

    def test_expiry_term_structure_and_concentrations(self):
        summary = expiry_summary(chain())
        self.assertEqual(classify_iv_term_structure(summary), "CONTANGO_IV")
        self.assertAlmostEqual(summary["oi_expiry_share"].sum(), 1)
        concentration = strike_concentration(chain(), top_n=2)
        self.assertEqual(len(concentration), 8)
        self.assertTrue(concentration["share"].between(0, 1).all())

    def test_missing_fields_are_null_and_quality_is_audited(self):
        raw = chain().iloc[[0]].drop(columns=["open_interest", "implied_volatility", "gamma"])
        result = normalize_chain(raw)
        flags = result.iloc[0]["data_quality_status"]
        self.assertIn("MISSING_OI", flags)
        self.assertIn("MISSING_IV", flags)
        self.assertIn("MISSING_GREEKS", flags)
        self.assertTrue(pd.isna(result.iloc[0]["open_interest"]))

    def test_realtime_requires_timing_and_entitlement_evidence(self):
        raw = chain().iloc[[0]].copy()
        raw["entitlement_status"] = "ENTITLEMENT_UNKNOWN"
        self.assertFalse(normalize_chain(raw).iloc[0]["is_realtime"])
        raw["entitlement_status"] = "ENTITLED"
        self.assertTrue(normalize_chain(raw).iloc[0]["is_realtime"])
        raw["freshness_status"] = "EOD_AUXILIARY"
        self.assertFalse(normalize_chain(raw).iloc[0]["is_realtime"])
        self.assertEqual(normalize_chain(raw).iloc[0]["freshness_status"], "EOD_AUXILIARY")

    def test_unavailable_provider_returns_no_fabricated_chain(self):
        provider = CQGOptionsProvider()
        self.assertEqual(provider.status()["status"], "INTERFACE_READY_PENDING_ENTITLEMENT")
        self.assertTrue(provider.fetch_chain("NQ").empty)
        features = derive_options_features(provider.fetch_chain("NQ"))
        self.assertIsNone(features["atm_iv"])
        self.assertFalse(features["assumption_dependent_features_included"])

    def test_registry_has_all_assets_and_prohibits_substitutes(self):
        registry = multi_asset_options_registry()
        self.assertEqual(set(registry["asset"]), {"NQ", "GC", "SI", "CL", "NG"})
        for asset, substitute in (("NQ", "QQQ"), ("NQ", "NDX"), ("GC", "GLD"), ("SI", "SLV"), ("CL", "USO"), ("NG", "UNG")):
            with self.assertRaises(ValueError):
                validate_futures_option_identity(asset, substitute)

    def test_assumption_dependent_features_excluded_by_default(self):
        result = derive_options_features(chain())
        self.assertFalse(result["assumption_dependent_features_included"])
        self.assertTrue(set(ASSUMPTION_DEPENDENT_FEATURES).isdisjoint(result))

    def test_archive_path_is_timestamped_and_gitignored(self):
        path = archive_path(ROOT / "data/update_cache/options", "NQ", "2026-01-02T03:04:05Z")
        self.assertIn("data/update_cache/options/NQ/20260102T030405Z.csv", path.as_posix())
        result = subprocess.run(["git", "check-ignore", "-q", str(path.relative_to(ROOT))], cwd=ROOT)
        self.assertEqual(result.returncode, 0)


class NQPart4Pass1GovernanceTests(unittest.TestCase):
    def test_frozen_parts_1_to_3_unchanged(self):
        result = subprocess.run(["git", "diff", "--quiet", REQUIRED_HEAD, "--", *FROZEN_PATHS], cwd=ROOT)
        self.assertEqual(result.returncode, 0)

    def test_scope_and_generated_handoff_prohibit_expansion(self):
        config = load_config()
        self.assertTrue(all(not value for value in config["scope"].values()))
        handoff = json.loads((ROOT / "analysis/nq/results/part4/pass1/part4_pass1_handoff.json").read_text())
        self.assertFalse(handoff["2026_outcomes_used_for_inference"])
        for key in ("predictive_research_performed", "technical_score_generated", "options_score_generated", "scenario_generated", "directional_recommendation_generated", "trade_plan_generated"):
            self.assertFalse(handoff[key])

    def test_outputs_do_not_emit_secret_assignments(self):
        paths = list((ROOT / "analysis/nq/results/part4/pass1").glob("*")) + [ROOT / "analysis/nq/research/PART4_PASS1_TECHNICAL_OPTIONS_AUDIT.md"]
        assignment = re.compile(r"(?i)(api[_-]?key|password|authorization|bearer)\s*[:=]\s*[^,\s\"']+")
        for path in paths:
            if path.is_file():
                self.assertIsNone(assignment.search(path.read_text(encoding="utf-8")), path.name)


if __name__ == "__main__":
    unittest.main()
