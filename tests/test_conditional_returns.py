import unittest

import pandas as pd

from src.analysis.conditional_returns import (
    compute_forward_observations,
    summarize_distributions,
)


class ConditionalReturnTests(unittest.TestCase):
    def setUp(self) -> None:
        self.regimes = pd.DataFrame(
            {
                "date": pd.to_datetime(["2020-01-03"]),
                "run_id": [0],
                "cluster": [1],
                "regime": ["High_Inflation_Slowdown"],
            }
        )
        self.prices = pd.DataFrame(
            {
                "date": pd.date_range("2020-01-01", periods=8, freq="D"),
                "Close": [100, 101, 102, 103, 104, 105, 106, 107],
            }
        )

    def test_forward_horizon_uses_trading_rows(self) -> None:
        output = compute_forward_observations(
            self.regimes,
            self.prices,
            asset="NQ",
            ticker="NQ=F",
            horizons=(3,),
        )
        self.assertEqual(output.iloc[0]["entry_date"], pd.Timestamp("2020-01-03"))
        self.assertEqual(output.iloc[0]["exit_date"], pd.Timestamp("2020-01-06"))
        self.assertAlmostEqual(output.iloc[0]["forward_return"], 105 / 102 - 1)

    def test_roll_window_includes_entry_and_exit(self) -> None:
        output = compute_forward_observations(
            self.regimes,
            self.prices,
            asset="NQ",
            ticker="NQ=F",
            horizons=(3,),
            return_suspect_dates={pd.Timestamp("2020-01-06")},
        )
        self.assertTrue(bool(output.iloc[0]["return_roll_suspect"]))

    def test_nonpositive_price_is_flagged_and_excluded(self) -> None:
        prices = self.prices.copy()
        prices.loc[5, "Close"] = -10
        output = compute_forward_observations(
            self.regimes,
            prices,
            asset="CL",
            ticker="CL=F",
            horizons=(3,),
        )
        self.assertTrue(bool(output.iloc[0]["nonpositive_price"]))
        self.assertTrue(pd.isna(output.iloc[0]["forward_return"]))

    def test_summary_has_unconditional_and_regime_rows(self) -> None:
        output = compute_forward_observations(
            self.regimes,
            self.prices,
            asset="NQ",
            ticker="NQ=F",
            horizons=(3,),
        )
        summary = summarize_distributions(output)
        self.assertEqual(set(summary["regime"]), {"All", "High_Inflation_Slowdown"})


if __name__ == "__main__":
    unittest.main()
