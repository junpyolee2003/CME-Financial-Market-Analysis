import unittest

import numpy as np
import pandas as pd

from src.analysis.silver import (contract_trace, cot_position_context, daily_price_diagnostics, dated_values,
                                 episode_uncertainty, macro_change_correlations, midpoint_percentile)


def cot_frame(rows):
    base = {"CFTC_Contract_Market_Code": "084691", "Open_Interest_All": 100, "M_Money_Positions_Long_All": 30,
            "M_Money_Positions_Short_All": 10, "Prod_Merc_Positions_Long_All": 5, "Prod_Merc_Positions_Short_All": 25,
            "Swap_Positions_Long_All": 20, "Swap__Positions_Short_All": 40}
    return pd.DataFrame([{**base, **row} for row in rows])


class SilverAnalysisTests(unittest.TestCase):
    def test_nonpositive_prices_do_not_produce_percentage_returns(self):
        out = daily_price_diagnostics(pd.DataFrame({"date": pd.bdate_range("2026-01-05", periods=4), "value": [10, 0, 12, 13.2]}))
        self.assertTrue(out.loc[[1, 2], "daily_return"].isna().all())
        self.assertAlmostEqual(out.loc[3, "daily_return"], .1)
        self.assertTrue(pd.isna(out.loc[3, "trailing_return_3d"]))

    def test_duplicate_source_dates_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            dated_values(pd.DataFrame({"date": ["2026-01-02", "2026-01-02"], "value": [1, 2]}))

    def test_drawdown_uses_trailing_high(self):
        values = list(range(1, 253)) + [126]
        out = daily_price_diagnostics(pd.DataFrame({"date": pd.bdate_range("2025-01-01", periods=253), "value": values}))
        self.assertAlmostEqual(out.iloc[-1].drawdown_from_252obs_high, 126 / 252 - 1)

    def test_midpoint_percentile_counts_ties_half(self):
        self.assertAlmostEqual(midpoint_percentile(np.array([1.0, 2.0, 2.0, 2.0])), (1 + 1.5) / 4)

    def test_cot_excludes_unknown_and_future_release_dates(self):
        frame = cot_frame([
            {"as_of_date": "2026-09-08", "release_date": "2026-09-11", "release_date_source": "rule"},
            {"as_of_date": "2026-09-15", "release_date": "2026-09-18", "release_date_source": "unknown_shutdown"},
            {"as_of_date": "2026-09-22", "release_date": "2026-09-25", "release_date_source": "rule"},
            {"as_of_date": "2026-09-29", "release_date": "2026-10-02", "release_date_source": "rule"},
        ])
        out = cot_position_context(frame, "2026-09-30", window=2, min_observations=2)
        self.assertEqual(list(out.as_of_date.dt.strftime("%Y-%m-%d")), ["2026-09-08", "2026-09-22"])
        self.assertTrue(out.weekly_net_change.isna().all())  # 14-day gap is not a weekly change
        self.assertEqual(out.iloc[-1].managed_money_net, 20)
        self.assertEqual(out.iloc[-1].producer_net, -20)
        self.assertEqual(out.iloc[-1].swap_net, -20)

    def test_cot_rejects_other_contracts(self):
        frame = cot_frame([{"as_of_date": "2026-09-08", "release_date": "2026-09-11", "release_date_source": "rule",
                            "CFTC_Contract_Market_Code": "088691"}])
        with self.assertRaisesRegex(ValueError, "contract code"):
            cot_position_context(frame, "2026-09-30")

    def test_single_episode_has_no_interval(self):
        obs = pd.DataFrame({"asset": "SI", "ticker": "SI=F", "horizon_days": 5, "run_id": [0, 0, 1, 1],
                            "regime": ["A", "A", "B", "B"], "signal_date": pd.date_range("2020-01-31", periods=4, freq="ME"),
                            "forward_return": [.01, .02, -.01, .03]})
        out = episode_uncertainty(obs, replications=50, seed=1)
        self.assertTrue(out.loc[out.regime.eq("A"), "median_ci_low"].isna().all())
        self.assertEqual(out.loc[out.regime.eq("All"), "ci_status"].iloc[0], "exploratory_episode_bootstrap")

    def test_correlations_require_identical_change_windows(self):
        dates = pd.to_datetime(["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"])
        daily = daily_price_diagnostics(pd.DataFrame({"date": dates, "value": [10, 11, 10.5, 11.5, 11]}))
        daily["return_roll_suspect"] = False
        macro = pd.DataFrame({"date": dates.delete(1), "value": [1.0, 1.1, 1.3, 1.2]})  # missing 01-05
        out = macro_change_correlations(daily, {"REAL10": macro}, {"REAL10": "first_difference_pp"},
                                        start="2025-01-01", training_end="2025-12-31")
        row = out.loc[out.period.eq("2026_to_snapshot") & out["sample"].eq("all_positive_pairs")].iloc[0]
        self.assertEqual(row.n_pairs, 2)  # 01-06 spans different windows and is dropped

    def test_contract_trace_matches_exact_close_and_flags_repeated_volume(self):
        continuous = pd.DataFrame({"date": ["2026-09-25", "2026-09-28", "2026-09-29"], "Close": [64.245, 61.22, 60.668],
                                   "Volume": [49, 1386, 1386]})
        contracts = {"SIU26": pd.DataFrame({"date": ["2026-09-25", "2026-09-28"], "Close": [64.245, 61.22]}),
                     "SIV26": pd.DataFrame({"date": ["2026-09-28", "2026-09-29"], "Close": [61.231, 60.668]})}
        out = contract_trace(continuous, contracts)
        self.assertEqual(list(out.matched_contract), ["SIU26", "SIU26", "SIV26"])
        self.assertEqual(list(out.volume_repeats_previous), [False, False, True])


if __name__ == "__main__":
    unittest.main()
