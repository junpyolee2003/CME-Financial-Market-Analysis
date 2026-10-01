import os
from pathlib import Path
import unittest

import numpy as np
import pandas as pd

from src.analysis.ng_strategy import (
    HISTORICAL_END,
    HISTORICAL_START,
    REQUIRED_SCENARIO_COLUMNS,
    REQUIRED_SIGNAL_COLUMNS,
    REQUIRED_TRADE_COLUMNS,
    apply_quantile_edges,
    calculate_technical_indicators,
    contract_expiry,
    corrected_quantile_edges,
    determine_active_contract,
    fixed_empirical_percentile,
    fibonacci_levels,
    interaction_robustness,
    max_contracts,
    position_risk,
    resample_weekly,
    seasonality_year_sensitivity,
    validate_required_columns,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESULT_DIR = PROJECT_ROOT / "analysis" / "results" / "ng" / "part3"


class NaturalGasStrategyUnitTests(unittest.TestCase):
    def test_current_observations_do_not_change_fixed_quantile_edges(self) -> None:
        dates = pd.Series(pd.date_range("2009-11-01", "2025-12-31", periods=100))
        values = pd.Series(np.arange(100, dtype=float))
        base = corrected_quantile_edges(values, dates)
        extended_dates = pd.concat([dates, pd.Series([pd.Timestamp("2026-10-01")])], ignore_index=True)
        extended_values = pd.concat([values, pd.Series([1_000_000.0])], ignore_index=True)
        updated = corrected_quantile_edges(extended_values, extended_dates)
        np.testing.assert_array_equal(base, updated)

    def test_pre_sample_observations_do_not_change_fixed_quantile_edges(self) -> None:
        dates = pd.Series(pd.date_range("2009-11-01", "2025-12-31", periods=100))
        values = pd.Series(np.arange(100, dtype=float))
        base = corrected_quantile_edges(values, dates)
        updated = corrected_quantile_edges(
            pd.concat([pd.Series([-1_000_000.0]), values], ignore_index=True),
            pd.concat([pd.Series([pd.Timestamp("2001-01-01")]), dates], ignore_index=True),
        )
        np.testing.assert_array_equal(base, updated)

    def test_empirical_percentile_uses_fixed_reference(self) -> None:
        dates = pd.Series([HISTORICAL_START, HISTORICAL_END, pd.Timestamp("2026-01-01")])
        values = pd.Series([1.0, 3.0, -999.0])
        self.assertEqual(fixed_empirical_percentile(2.0, values, dates), 0.5)

    def test_quantile_edges_apply_to_oos_value(self) -> None:
        dates = pd.Series(pd.date_range("2010-01-01", periods=100, freq="30D"))
        values = pd.Series(np.arange(100, dtype=float))
        edges = corrected_quantile_edges(values, dates)
        self.assertEqual(apply_quantile_edges(pd.Series([1_000.0]), edges).iloc[0], "Q5")

    def test_contract_expiry_is_three_business_days_before_delivery(self) -> None:
        self.assertEqual(contract_expiry(pd.Timestamp("2026-11-01")), pd.Timestamp("2026-10-28"))

    def test_active_contract_requires_unexpired_positive_volume(self) -> None:
        curve = pd.DataFrame(
            {
                "symbol": ["expired", "active", "later"],
                "delivery_month": pd.to_datetime(["2026-10-01", "2026-11-01", "2026-12-01"]),
                "expiry_date": pd.to_datetime(["2026-09-28", "2026-10-28", "2026-11-26"]),
                "price": [2.9, 3.0, 3.2],
                "volume": [100, 50, 500],
            }
        )
        self.assertEqual(determine_active_contract(curve, pd.Timestamp("2026-10-01")).symbol, "active")

    def test_technical_calculations_and_weekly_resampling(self) -> None:
        dates = pd.bdate_range("2024-01-01", periods=260)
        close = pd.Series(np.linspace(2.0, 4.0, len(dates)))
        frame = pd.DataFrame({"date": dates, "Open": close - .01, "High": close + .05, "Low": close - .05, "Close": close, "Volume": 100})
        output = calculate_technical_indicators(frame)
        self.assertAlmostEqual(output.iloc[-1].MA200, close.tail(200).mean())
        self.assertTrue(0 <= output.iloc[-1].RSI14 <= 100)
        self.assertGreater(output.iloc[-1].ATR14, 0)
        weekly = resample_weekly(frame)
        self.assertLess(len(weekly), len(frame))

    def test_technical_indicators_have_no_future_leakage(self) -> None:
        dates = pd.bdate_range("2023-01-01", periods=260)
        close = pd.Series(3 + np.sin(np.arange(260) / 11))
        frame = pd.DataFrame({"date": dates, "Open": close, "High": close + .1, "Low": close - .1, "Close": close, "Volume": 100})
        truncated = calculate_technical_indicators(frame.iloc[:220]).iloc[-1]
        full_at_same_date = calculate_technical_indicators(frame).iloc[219]
        for column in ("MA5", "MA20", "MA60", "MA120", "MA200", "RSI14", "MACD", "MACD_signal", "ATR14", "BB_upper", "BB_lower"):
            self.assertAlmostEqual(truncated[column], full_at_same_date[column], places=12, msg=column)

    def test_indicator_formula_components(self) -> None:
        dates = pd.bdate_range("2024-01-01", periods=220)
        close = pd.Series(np.linspace(2, 5, 220) + np.sin(np.arange(220) / 7) * .05)
        frame = pd.DataFrame({"date": dates, "Open": close - .02, "High": close + .08, "Low": close - .07, "Close": close, "Volume": 100})
        output = calculate_technical_indicators(frame)
        last = output.iloc[-1]
        self.assertAlmostEqual(last.MA20, close.tail(20).mean())
        std20 = close.tail(20).std(ddof=1)
        self.assertAlmostEqual(last.BB_upper, close.tail(20).mean() + 2 * std20)
        self.assertAlmostEqual(last.BB_lower, close.tail(20).mean() - 2 * std20)
        self.assertAlmostEqual(last.MACD, last.EMA12 - last.EMA26)
        self.assertAlmostEqual(last.MACD_histogram, last.MACD - last.MACD_signal)

    def test_fibonacci_levels_are_ordered_inside_swing(self) -> None:
        dates = pd.bdate_range("2024-01-01", periods=252)
        close = pd.Series(np.linspace(2, 4, 252))
        data = calculate_technical_indicators(pd.DataFrame({"date": dates, "Open": close, "High": close + .1, "Low": close - .1, "Close": close, "Volume": 1}))
        levels = fibonacci_levels(data)
        self.assertEqual(list(levels.retracement), [.236, .382, .5, .618, .786])
        self.assertTrue(levels.level.between(levels.swing_low, levels.swing_high).all())

    def test_interaction_minimum_n_and_status(self) -> None:
        frame = pd.DataFrame({"release_date": pd.date_range("2020-01-01", periods=19, freq="W"), "a": "x", "b": "y"})
        for horizon in (5, 10, 20):
            frame[f"fwd_ret_{horizon}d"] = np.linspace(-.01, .01, len(frame))
        output = interaction_robustness(frame, "test", ["a", "b"], resamples=20)
        self.assertTrue(output.robustness_status.eq("insufficient").all())
        self.assertTrue(output.n.lt(20).all())

    def test_seasonality_reports_distinct_years(self) -> None:
        dates = pd.bdate_range("2010-01-01", "2012-12-31")
        frame = pd.DataFrame({"date": dates})
        for horizon in (5, 10, 20):
            frame[f"fwd_ret_{horizon}d"] = .01
            frame[f"max_upside_{horizon}d"] = .02
            frame[f"max_downside_{horizon}d"] = -.01
        output = seasonality_year_sensitivity(frame)
        self.assertTrue({"daily_start_point_n", "distinct_years", "year_level_median"}.issubset(output.columns))
        self.assertTrue(output.distinct_years.le(3).all())

    def test_position_risk_and_contract_sizing(self) -> None:
        risk = position_risk(3.0, 2.9, 3.2, 3.3)
        self.assertAlmostEqual(risk["dollar_risk_per_contract"], 1_000.0)
        self.assertAlmostEqual(risk["risk_reward_t1"], 2.0)
        self.assertEqual(max_contracts(2_500, risk["dollar_risk_per_contract"]), 2)


class NaturalGasStrategyOutputTests(unittest.TestCase):
    def test_all_required_prompt3_outputs_exist_and_are_nonempty(self) -> None:
        names = {
            "prompt1_prompt2_audit.csv", "current_market_snapshot.csv",
            "current_fundamental_refresh.csv", "live_futures_curve.csv",
            "curve_historical_context.csv", "options_snapshot.csv",
            "weather_current_part3.csv", "catalyst_calendar.csv",
            "technical_indicators_daily.csv", "technical_indicators_weekly.csv",
            "support_resistance.csv", "fibonacci_levels.csv", "technical_state.csv",
            "signal_matrix.csv", "scenario_analysis.csv", "trade_plan.csv",
            "risk_plan.csv", "evidence_integration.csv",
        }
        for name in names:
            path = RESULT_DIR / name
            self.assertTrue(path.exists(), name)
            self.assertGreater(len(pd.read_csv(path)), 0, name)

    def test_strategy_output_schemas(self) -> None:
        validate_required_columns(pd.read_csv(RESULT_DIR / "signal_matrix.csv"), REQUIRED_SIGNAL_COLUMNS, "signal")
        validate_required_columns(pd.read_csv(RESULT_DIR / "scenario_analysis.csv"), REQUIRED_SCENARIO_COLUMNS, "scenario")
        validate_required_columns(pd.read_csv(RESULT_DIR / "trade_plan.csv"), REQUIRED_TRADE_COLUMNS, "trade")

    def test_live_curve_is_actual_contract_specific_and_separate_from_continuous(self) -> None:
        curve = pd.read_csv(RESULT_DIR / "live_futures_curve.csv")
        self.assertTrue(curve.symbol.str.match(r"NG[A-Z]\d{2}\.NYM").all())
        self.assertFalse(curve.symbol.eq("NG=F").any())
        self.assertEqual(curve.active_contract.sum(), 1)
        self.assertTrue(curve.open_interest.isna().all())
        self.assertTrue(pd.to_datetime(curve.delivery_month).is_monotonic_increasing)

    def test_technical_exports_label_continuous_and_actual_series(self) -> None:
        daily = pd.read_csv(RESULT_DIR / "technical_indicators_daily.csv")
        weekly = pd.read_csv(RESULT_DIR / "technical_indicators_weekly.csv")
        self.assertTrue({"continuous_daily", "actual_contract_daily"}.issubset(set(daily.series_type)))
        self.assertTrue({"continuous_weekly", "actual_contract_weekly"}.issubset(set(weekly.series_type)))
        self.assertTrue(daily.loc[daily.series_type.eq("continuous_daily"), "source"].str.contains("roll affected").all())

    def test_options_unavailability_is_explicit(self) -> None:
        options = pd.read_csv(RESULT_DIR / "options_snapshot.csv")
        self.assertEqual(options.iloc[0].status, "PARTIAL")
        self.assertTrue(pd.isna(options.iloc[0].atm_implied_volatility))

    def test_weather_probabilities_are_not_fabricated(self) -> None:
        weather = pd.read_csv(RESULT_DIR / "weather_current_part3.csv")
        cpc = weather.loc[weather.forecast_block.eq("8_14_day_cpc")]
        for row in cpc.itertuples(index=False):
            available = sum(pd.notna(value) for value in (row.above_normal_probability, row.near_normal_probability, row.below_normal_probability))
            self.assertEqual(available, 1)

    def test_trade_plan_requires_confirmation_and_has_active_no_trade(self) -> None:
        trades = pd.read_csv(RESULT_DIR / "trade_plan.csv")
        self.assertEqual(trades.loc[trades.plan.eq("No trade"), "status"].iloc[0], "ACTIVE")
        directional = trades.loc[~trades.plan.eq("No trade")]
        self.assertTrue(directional.status.eq("WAITING_FOR_TRIGGER").all())
        self.assertTrue(directional.risk_reward_t1.gt(1).all())

    def test_risk_plan_contract_arithmetic(self) -> None:
        risk = pd.read_csv(RESULT_DIR / "risk_plan.csv")
        expected = risk.stop_distance_usd_per_mmbtu * risk.contract_multiplier_mmbtu
        np.testing.assert_allclose(risk.dollar_risk_per_contract, expected)
        self.assertEqual(set(risk.tick_value_usd), {1.0, 10.0})

    def test_historical_outputs_retain_fixed_window(self) -> None:
        mapping = pd.read_csv(RESULT_DIR / "historical_mapping.csv")
        self.assertTrue(mapping.historical_start.eq(str(HISTORICAL_START.date())).all())
        self.assertTrue(mapping.historical_end.eq(str(HISTORICAL_END.date())).all())

    def test_roll_audit_has_all_required_samples(self) -> None:
        audit = pd.read_csv(RESULT_DIR / "curve_roll_sensitivity_audit.csv")
        self.assertEqual(set(audit["sample"]), {"ALL", "EXCLUDE_RETURN_ROLL_SUSPECTS", "EXCLUDE_RETURN_OR_VOLUME_ROLL_SUSPECTS"})
        self.assertEqual(set(audit.finding), {"c2_minus_c1", "c4_minus_c1"})

    def test_snapshot_has_timestamp_source_and_partial_metadata(self) -> None:
        snapshot = pd.read_csv(RESULT_DIR / "current_market_snapshot.csv")
        self.assertTrue(snapshot.analysis_as_of.notna().all())
        self.assertTrue(snapshot.source.notna().all())
        self.assertTrue(snapshot.status.notna().all())
        self.assertTrue(snapshot.status.astype(str).str.contains("PARTIAL").any())

    def test_native_frequency_outputs_are_not_pseudo_replicated(self) -> None:
        part2 = RESULT_DIR.parent / "part2"
        for filename, date_column in (("ng_storage_panel.csv", "release_date"), ("ng_production_panel.csv", "period"), ("ng_lng_panel.csv", "period"), ("ng_cftc_panel.csv", "release_date")):
            frame = pd.read_csv(part2 / filename)
            self.assertFalse(frame[date_column].duplicated().any(), filename)

    def test_required_figures_exist(self) -> None:
        figures = list((RESULT_DIR / "figures").glob("*.png"))
        self.assertGreaterEqual(len(figures), 13)
        self.assertTrue(all(path.stat().st_size > 10_000 for path in figures))

    def test_no_secret_values_in_prompt3_outputs(self) -> None:
        secrets = [os.environ.get("FRED_API_KEY"), os.environ.get("EIA_API_KEY")]
        paths = [*RESULT_DIR.glob("*.csv"), PROJECT_ROOT / "analysis/ng/PART3_CURRENT_MARKET_STRATEGY.md", PROJECT_ROOT / "analysis/ng/PART3_VALIDATION_SUMMARY.md", PROJECT_ROOT / "analysis/ng/handoff_prompt3.json", PROJECT_ROOT / "scripts/build_ng_strategy_part3.py", PROJECT_ROOT / "src/analysis/ng_strategy.py"]
        for path in paths:
            content = path.read_text(encoding="utf-8", errors="ignore")
            for secret in filter(None, secrets):
                self.assertNotIn(secret, content, msg=str(path))


if __name__ == "__main__":
    unittest.main()
