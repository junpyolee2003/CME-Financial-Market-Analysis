import unittest
from datetime import datetime

import numpy as np
import pandas as pd

from src.analysis.wti import (dated_values, daily_price_diagnostics, episode_uncertainty,
                              seasonal_inventory, cot_position_context, historical_curve,
                              macro_change_correlations)


class WtiAnalysisTests(unittest.TestCase):
    def test_negative_prices_preserve_dollars_but_not_percentage_returns(self):
        prices = pd.DataFrame({"date": pd.bdate_range("2020-04-17", periods=4), "value": [20, -37.63, 10, 11]})
        out = daily_price_diagnostics(prices)
        self.assertEqual(out.loc[1, "value"], -37.63)
        self.assertAlmostEqual(out.loc[1, "dollar_change"], -57.63)
        self.assertTrue(out.loc[[1, 2], "daily_return"].isna().all())
        self.assertAlmostEqual(out.loc[3, "daily_return"], .1)
        self.assertTrue(pd.isna(out.loc[3, "trailing_return_3d"]))

    def test_duplicate_source_dates_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            dated_values(pd.DataFrame({"date": ["2026-01-02", "2026-01-02"], "value": [1, 2]}))

    def test_seasonal_mean_uses_only_prior_years_and_requires_all_five(self):
        dates = [datetime.fromisocalendar(y, 10, 5) for y in range(2020, 2027)]
        frame = pd.DataFrame({"date": dates, "value": [10, 20, 30, 40, 50, 60, 1000000]})
        out = seasonal_inventory(frame)
        row = out.loc[out.iso_year.eq(2025)].iloc[0]
        self.assertEqual(row.prior_5y_same_iso_week_mean, 30)
        self.assertEqual(row.seasonal_comparison_years, "2020|2021|2022|2023|2024")
        self.assertAlmostEqual(row.deviation_pct, 1)
        self.assertTrue(out.loc[out.iso_year.eq(2024), "prior_5y_same_iso_week_mean"].isna().all())

    def test_missing_iso_week_53_is_not_interpolated(self):
        frame = pd.DataFrame({"date": ["2015-12-31", "2016-12-30", "2017-12-29", "2018-12-28", "2019-12-27", "2020-12-31"], "value": [1, 2, 3, 4, 5, 6]})
        row = seasonal_inventory(frame).iloc[-1]
        self.assertEqual(row.seasonal_years_available, 1)
        self.assertTrue(pd.isna(row.prior_5y_same_iso_week_mean))

    def cot_fixture(self):
        return pd.DataFrame({"CFTC_Contract_Market_Code": ["067651"] * 4,
            "as_of_date": ["2026-01-06", "2026-01-13", "2026-01-20", "2026-01-27"],
            "release_date": ["2026-01-09", "2026-01-16", None, "2026-01-30"],
            "release_date_source": ["rule", "rule", "unknown_shutdown", "rule"],
            "M_Money_Positions_Long_All": [30, 40, 500, 50],
            "M_Money_Positions_Short_All": [20, 20, 20, 20], "Open_Interest_All": [100] * 4})

    def test_cot_reference_date_does_not_make_unreleased_data_available(self):
        out = cot_position_context(self.cot_fixture(), "2026-01-15")
        self.assertEqual(len(out), 1)
        self.assertEqual(out.iloc[0].as_of_date, pd.Timestamp("2026-01-06"))
        self.assertEqual(out.iloc[0].managed_money_net, 10)

    def test_cot_unknown_release_is_excluded_and_percentile_uses_midrank(self):
        out = cot_position_context(self.cot_fixture(), "2026-02-01", window=3, min_observations=3)
        self.assertEqual(len(out), 3)
        self.assertAlmostEqual(out.iloc[-1].net_oi_trailing_52_report_percentile, 2.5/3)
        self.assertTrue(pd.isna(out.iloc[-1].weekly_net_change))  # reference dates separated by 14 days

    def test_single_episode_cannot_supply_across_episode_confidence_interval(self):
        obs = pd.DataFrame({"asset": ["CL"]*3, "ticker": ["CL=F"]*3, "horizon_days": [5]*3,
            "regime": ["High_Inflation_Slowdown"]*3, "run_id": [1]*3,
            "signal_date": pd.to_datetime(["2026-01-30", "2026-02-27", "2026-03-31"]), "forward_return": [.01, -.01, .05]})
        out = episode_uncertainty(obs, replications=20)
        self.assertTrue(out.n_episodes.eq(1).all())
        self.assertTrue(out.median_ci_low.isna().all())
        self.assertTrue(out.ci_status.eq("insufficient_episodes").all())
        obs.loc[2, "run_id"] = 2
        pd.testing.assert_frame_equal(episode_uncertainty(obs, replications=20, seed=7), episode_uncertainty(obs, replications=20, seed=7))

    def test_macro_changes_must_cover_identical_dates_without_forward_fill(self):
        daily = daily_price_diagnostics(pd.DataFrame({"date": ["2026-01-01", "2026-01-02", "2026-01-05", "2026-01-06"], "value": [100, 101, 102, 103]}))
        daily["return_roll_suspect"] = False
        macro = pd.DataFrame({"date": ["2026-01-01", "2026-01-05", "2026-01-06"], "value": [2, 3, 4]})
        result = macro_change_correlations(daily, {"REAL10": macro}, {"REAL10": "first_difference_pp"}, start="2009-01-01", training_end="2025-12-31")
        row = result.loc[result.period.eq("2026_to_snapshot") & result["sample"].eq("all_positive_pairs")].iloc[0]
        self.assertEqual(row.n_pairs, 1)  # Jan 5 change has a different start date
        self.assertEqual(row.first_date, pd.Timestamp("2026-01-06"))

    def test_curve_uses_only_observed_dates_shared_by_four_slots(self):
        frames = {f"M{i}": pd.DataFrame({"date": ["2024-04-04", "2024-04-05"], "value": [90-i, 91-i]}) for i in range(1, 5)}
        frames["M4"] = frames["M4"].iloc[[0]]
        out = historical_curve(frames)
        self.assertEqual(len(out), 1)
        self.assertEqual(out.iloc[0].M1_minus_M2, 1)
        self.assertEqual(out.iloc[0].curve_state, "backwardation")


if __name__ == "__main__":
    unittest.main()
