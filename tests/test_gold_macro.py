import unittest

import numpy as np
import pandas as pd
import statsmodels.api as sm

from src.analysis.gold_macro import (
    CELLS, distribution_summary, factor_observations, fit_regression,
    normalize_series, prepare_panel, regime_observations, regression_summary,
    window_flags,
)


class GoldMacroTests(unittest.TestCase):
    def setUp(self):
        self.dates = pd.bdate_range("2020-01-01", periods=35)
        self.gold = pd.DataFrame({"date": self.dates, "Close": 100 + np.arange(35)})
        self.real = pd.DataFrame({"date": self.dates, "value": 1 + np.arange(35) * .01})
        self.dollar = pd.DataFrame({"date": self.dates, "Close": 120 - np.arange(35)})

    def observations(self, real=None, gold=None):
        panel = prepare_panel(self.gold if gold is None else gold,
                              self.real if real is None else real, self.dollar)
        return factor_observations(panel, [3], str(self.dates[8].date()),
                                   str(self.dates[25].date()), set(), set())

    def test_regression_and_condition_have_different_time_windows(self):
        reg, cond = self.observations()
        self.assertAlmostEqual(reg.iloc[0].gold_return, 108 / 105 - 1)
        self.assertAlmostEqual(cond.iloc[0].forward_return, 111 / 108 - 1)
        self.assertEqual(cond.iloc[0].factor_start_date, self.dates[4])
        self.assertEqual(cond.iloc[0].factor_end_date, self.dates[7])
        self.assertEqual(cond.iloc[0].condition, "RY_up_DXY_down")
        self.assertTrue((cond.factor_end_date < cond.signal_date).all())

    def test_future_factor_mutation_cannot_change_past_condition(self):
        _, original = self.observations()
        changed = self.real.copy()
        changed.loc[changed.date >= self.dates[8], "value"] = -100
        _, mutated = self.observations(real=changed)
        self.assertEqual(original.iloc[0].condition, mutated.iloc[0].condition)
        self.assertEqual(original.iloc[0].real_yield_change_pp, mutated.iloc[0].real_yield_change_pp)

    def test_missing_factor_does_not_compress_gold_calendar_or_fill_zero(self):
        real = self.real.drop(index=7)
        reg, cond = self.observations(real=real)
        self.assertFalse(cond.iloc[0].valid)
        self.assertTrue(pd.isna(cond.iloc[0].real_yield_change_pp))
        self.assertEqual(cond.iloc[0].exit_date, self.dates[11])
        self.assertAlmostEqual(reg.iloc[0].gold_return, 108 / 105 - 1)

    def test_zero_changes_are_not_classified_as_up_or_down(self):
        real = self.real.copy()
        real["value"] = 1.0
        _, cond = self.observations(real=real)
        self.assertTrue((cond.condition == "zero_change").all())
        summary = distribution_summary(cond, "condition", list(CELLS), 20, conditional=True)
        self.assertTrue((summary.n_valid == 0).all())
        self.assertTrue(summary["mean"].isna().all())
        self.assertTrue(summary.low_sample_warning.all())

    def test_nonpositive_gold_is_invalid(self):
        gold = self.gold.copy()
        gold.loc[8, "Close"] = 0
        reg, cond = self.observations(gold=gold)
        self.assertFalse(reg.iloc[0].valid)
        self.assertFalse(cond.iloc[0].valid)

    def test_duplicate_dates_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            normalize_series(pd.concat([self.real, self.real.iloc[:1]]), "value", "test")

    def test_roll_flags_include_both_endpoints(self):
        flags = {self.dates[8], self.dates[11]}
        forward = window_flags(self.dates, flags, 3, forward=True)
        self.assertTrue(forward[5])
        self.assertTrue(forward[11])
        self.assertFalse(forward[12])

    def test_regime_exact_entries_and_existing_metrics(self):
        signals = pd.DataFrame({"date": [self.dates[8]], "run_id": [0], "cluster": [0], "regime": ["test"]})
        obs = regime_observations(signals, self.gold, [3, 5, 10], {self.dates[9]}, set())
        summary = distribution_summary(obs, "regime", ["test"], 20)
        base = summary.loc[(summary.horizon_days == 3) & (summary["sample"] == "all")]
        self.assertTrue((base.n_valid == 1).all())
        self.assertAlmostEqual(base.iloc[0]["mean"], 111 / 108 - 1)
        self.assertAlmostEqual(base.iloc[0].expected_shortfall_10, 111 / 108 - 1)
        filtered = summary.loc[summary["sample"] == "exclude_return_suspects"]
        self.assertTrue((filtered.n_valid == 0).all())

    def test_regime_missing_interior_close_fails_instead_of_shortening_window(self):
        signals = pd.DataFrame({"date": [self.dates[8]], "run_id": [0], "cluster": [0], "regime": ["test"]})
        gold = self.gold.copy()
        gold.loc[9, "Close"] = np.nan
        with self.assertRaisesRegex(ValueError, "shortened"):
            regime_observations(signals, gold, [3], set(), set())

    def synthetic_regression(self):
        rng = np.random.default_rng(29)
        n = 300
        real, dollar = rng.normal(0, .1, n), rng.normal(0, .02, n)
        return pd.DataFrame({"gold_return": .001 - .04 * real - .6 * dollar + rng.normal(0, .001, n),
                             "real_yield_change_pp": real, "dxy_return": dollar,
                             "gold_position": np.arange(n)})

    def test_hac_matches_statsmodels_on_complete_grid(self):
        data = self.synthetic_regression()
        beta, se, r2 = fit_regression(data, 5)
        x = sm.add_constant(data[["real_yield_change_pp", "dxy_return"]])
        reference = sm.OLS(data.gold_return, x).fit(cov_type="HAC", cov_kwds={"maxlags": 5, "use_correction": True})
        np.testing.assert_allclose(beta, reference.params, rtol=1e-10)
        np.testing.assert_allclose(se, reference.bse, rtol=1e-10)
        self.assertGreater(r2, .98)

    def test_hac_does_not_treat_gaps_as_adjacent_sessions(self):
        data = self.synthetic_regression()
        data["gold_position"] *= 10
        beta, se, _ = fit_regression(data, 3)
        x = sm.add_constant(data[["real_yield_change_pp", "dxy_return"]])
        reference = sm.OLS(data.gold_return, x).fit(cov_type="HC1")
        np.testing.assert_allclose(se, reference.bse, rtol=1e-10)

    def test_real_yield_10bp_units(self):
        data = self.synthetic_regression()
        data["horizon_days"], data["valid"] = 3, True
        data["return_roll_suspect"], data["volume_roll_suspect"] = False, False
        data["signal_date"] = pd.bdate_range("2020-01-01", periods=len(data))
        data["entry_date"], data["exit_date"] = data.signal_date, data.signal_date
        result = regression_summary(data, 20)
        row = result.loc[(result.term == "real_yield_change_pp") & (result["sample"] == "all")].iloc[0]
        # -0.04 decimal per 1 percentage point -> approximately -0.4% per 10bp.
        self.assertAlmostEqual(row.effect_10bp_gold_pct_points, row.coefficient * .1 * 100)
        self.assertAlmostEqual(row.effect_10bp_gold_pct_points, -.4, delta=.03)


if __name__ == "__main__":
    unittest.main()
