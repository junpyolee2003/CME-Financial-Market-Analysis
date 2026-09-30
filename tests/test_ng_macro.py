import unittest

import numpy as np
import pandas as pd

from src.analysis.ng_macro import (
    HISTORICAL_END,
    REQUIRED_EVIDENCE_COLUMNS,
    benjamini_hochberg,
    build_variable_specs,
    historical_only,
    prepare_ng_target_panel,
    validate_evidence_output,
    validate_historical_cutoff,
)


class NaturalGasTargetTests(unittest.TestCase):
    def setUp(self) -> None:
        dates = pd.bdate_range("2020-01-01", periods=90)
        close = pd.Series(np.arange(100.0, 190.0))
        self.prices = pd.DataFrame(
            {
                "date": dates,
                "Close": close,
                "High": close + 2.0,
                "Low": close - 3.0,
                "Volume": np.arange(1_000, 1_090),
            }
        )

    def test_forward_return_alignment_excludes_entry_day(self) -> None:
        panel = prepare_ng_target_panel(self.prices)
        self.assertAlmostEqual(panel.loc[0, "fwd_ret_5d"], 105.0 / 100.0 - 1.0)
        self.assertEqual(panel.loc[0, "exit_date_5d"], self.prices.loc[5, "date"])

    def test_future_path_extrema_exclude_entry_row(self) -> None:
        prices = self.prices.copy()
        prices.loc[0, "High"] = 10_000.0
        prices.loc[0, "Low"] = -10_000.0
        panel = prepare_ng_target_panel(prices)
        self.assertAlmostEqual(panel.loc[0, "max_upside_5d"], 107.0 / 100.0 - 1.0)
        self.assertAlmostEqual(panel.loc[0, "max_downside_5d"], 98.0 / 100.0 - 1.0)

    def test_volatility_uses_annualized_log_return_standard_deviation(self) -> None:
        panel = prepare_ng_target_panel(self.prices)
        expected = np.log(self.prices["Close"]).diff().iloc[1:6].std(ddof=1) * np.sqrt(252.0)
        self.assertAlmostEqual(panel.loc[5, "HV5"], expected)

    def test_roll_window_includes_entry_and_exit(self) -> None:
        panel = prepare_ng_target_panel(
            self.prices,
            return_suspect_dates={self.prices.loc[5, "date"]},
            volume_suspect_dates={self.prices.loc[3, "date"]},
        )
        self.assertTrue(bool(panel.loc[0, "return_roll_suspect_5d"]))
        self.assertTrue(bool(panel.loc[0, "volume_roll_suspect_5d"]))
        self.assertFalse(bool(panel.loc[6, "return_roll_suspect_5d"]))

    def test_no_future_price_changes_explanatory_or_backward_columns(self) -> None:
        original = prepare_ng_target_panel(self.prices)
        changed_prices = self.prices.copy()
        changed_prices.loc[10:, ["Close", "High", "Low"]] *= 3.0
        changed = prepare_ng_target_panel(changed_prices)
        for column in ("Close", "High", "Low", "Volume", "ret_1d"):
            pd.testing.assert_series_equal(original.loc[:9, column], changed.loc[:9, column])


class NaturalGasResearchGuardrailTests(unittest.TestCase):
    def test_explanatory_registry_has_no_natural_gas_feature(self) -> None:
        for spec in build_variable_specs():
            self.assertNotIn("natural_gas", spec.column.lower())
            self.assertFalse(spec.variable.lower().startswith("natural gas"))

    def test_historical_cutoff_excludes_2026_and_nulls_late_paths(self) -> None:
        frame = pd.DataFrame(
            {
                "date": pd.to_datetime(["2025-12-30", "2026-01-02"]),
                "exit_date_5d": pd.to_datetime(["2026-01-07", "2026-01-09"]),
                "fwd_ret_5d": [0.1, 0.2],
                "max_upside_5d": [0.2, 0.3],
                "max_downside_5d": [-0.1, -0.2],
            }
        )
        historical = historical_only(frame)
        self.assertEqual(len(historical), 1)
        self.assertTrue(pd.isna(historical.iloc[0]["fwd_ret_5d"]))
        self.assertLessEqual(historical["date"].max(), HISTORICAL_END)
        validate_historical_cutoff(historical)

    def test_fdr_is_deterministic_and_monotone_by_rank(self) -> None:
        values = pd.Series([0.04, 0.001, 0.03, np.nan, 0.20])
        first = benjamini_hochberg(values)
        second = benjamini_hochberg(values)
        pd.testing.assert_series_equal(first, second)
        ordered = first.loc[values.dropna().sort_values().index]
        self.assertTrue(ordered.is_monotonic_increasing)

    def test_evidence_required_columns(self) -> None:
        complete = pd.DataFrame(columns=sorted(REQUIRED_EVIDENCE_COLUMNS))
        validate_evidence_output(complete)
        with self.assertRaises(ValueError):
            validate_evidence_output(complete.drop(columns="variable"))


if __name__ == "__main__":
    unittest.main()
