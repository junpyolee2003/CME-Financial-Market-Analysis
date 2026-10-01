import os
from pathlib import Path
import unittest

import numpy as np
import pandas as pd

from src.analysis.ng_fundamentals import (
    MIN_INTERACTION_N,
    REQUIRED_EVIDENCE_COLUMNS,
    REQUIRED_SNAPSHOT_COLUMNS,
    assign_historical_quantiles,
    attach_targets,
    benjamini_hochberg,
    build_cftc_panel,
    build_seasonality,
    build_storage_panel,
    season_phase,
    summarize_interaction,
    validate_no_pseudo_replication,
    validate_required_columns,
    validate_snapshot,
    validate_weather_separation,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESULT_DIR = PROJECT_ROOT / "analysis" / "results" / "ng" / "part2"


def target_frame(dates: pd.DatetimeIndex) -> pd.DataFrame:
    frame = pd.DataFrame({"date": dates})
    for horizon in (5, 10, 20):
        frame[f"exit_date_{horizon}d"] = frame["date"] + pd.offsets.BDay(horizon)
        frame[f"fwd_ret_{horizon}d"] = np.linspace(0.01, 0.03, len(frame))
        frame[f"max_upside_{horizon}d"] = frame[f"fwd_ret_{horizon}d"] + 0.02
        frame[f"max_downside_{horizon}d"] = frame[f"fwd_ret_{horizon}d"] - 0.03
    return frame


class NaturalGasFundamentalUnitTests(unittest.TestCase):
    def test_storage_surplus_calculation(self) -> None:
        dates = pd.to_datetime(
            ["2015-01-02", "2016-01-08", "2017-01-06", "2018-01-05", "2019-01-04", "2020-01-03"]
        )
        raw = pd.DataFrame({"date": dates, "value": [100, 110, 120, 130, 140, 175]})
        targets = target_frame(pd.bdate_range("2015-01-08", "2020-01-15"))
        panel = build_storage_panel(raw, targets)
        latest = panel.loc[panel["date"].eq(pd.Timestamp("2020-01-03"))].iloc[0]
        self.assertAlmostEqual(latest["five_year_average"], 120.0)
        self.assertAlmostEqual(latest["storage_surplus_5y_bcf"], 55.0)

    def test_forward_return_alignment_uses_first_trading_day_on_or_after_release(self) -> None:
        panel = pd.DataFrame({"release_date": pd.to_datetime(["2020-01-04"]), "x": [1.0]})
        targets = target_frame(pd.bdate_range("2020-01-03", periods=30))
        attached = attach_targets(panel, targets)
        self.assertEqual(attached.iloc[0]["entry_date"], pd.Timestamp("2020-01-06"))

    def test_native_frequency_duplicate_guard(self) -> None:
        duplicate_weekly = pd.DataFrame({"release_date": pd.to_datetime(["2020-01-01", "2020-01-01"])})
        with self.assertRaises(ValueError):
            validate_no_pseudo_replication({"storage": duplicate_weekly})

    def test_historical_and_current_weather_are_separate(self) -> None:
        historical = pd.DataFrame({"period": pd.to_datetime(["2020-01-01"]), "temperature_f": [40.0]})
        current = pd.DataFrame({"dataset_type": ["current_forecast"], "forecast_temperature_f": [60.0]})
        validate_weather_separation(historical, current)
        with self.assertRaises(ValueError):
            validate_weather_separation(historical.assign(short_forecast="warm"), current)

    def test_cftc_net_position_calculation(self) -> None:
        raw = pd.DataFrame(
            {
                "Report_Date_as_YYYY-MM-DD": ["2020-01-07"],
                "M_Money_Positions_Long_All": [120],
                "M_Money_Positions_Short_All": [80],
                "Prod_Merc_Positions_Long_All": [50],
                "Prod_Merc_Positions_Short_All": [70],
                "Open_Interest_All": [500],
                "release_date": ["2020-01-10"],
            }
        )
        panel = build_cftc_panel(raw, target_frame(pd.bdate_range("2020-01-10", periods=30)))
        self.assertEqual(panel.iloc[0]["managed_money_net"], 40)
        self.assertEqual(panel.iloc[0]["producer_merchant_net"], -20)

    def test_seasonal_bucket_assignment(self) -> None:
        self.assertEqual(season_phase(1), "withdrawal")
        self.assertEqual(season_phase(4), "shoulder_transition")
        self.assertEqual(season_phase(7), "injection")
        self.assertEqual(season_phase(10), "shoulder_transition")

    def test_current_snapshot_freshness_metadata(self) -> None:
        snapshot = pd.DataFrame(
            [
                {
                    "block": "storage", "metric": "working_gas", "value": 1,
                    "unit": "Bcf", "observation_date": "2026-09-18",
                    "collection_date": "2026-10-01", "source": "EIA",
                    "freshness": "current", "status": "available", "notes": "",
                }
            ]
        )
        validate_snapshot(snapshot)
        with self.assertRaises(ValueError):
            validate_snapshot(snapshot.assign(freshness=np.nan))

    def test_interaction_minimum_n_handling(self) -> None:
        frame = target_frame(pd.bdate_range("2020-01-01", periods=MIN_INTERACTION_N - 1))
        frame["release_date"] = frame["date"]
        frame["a"] = "low"
        frame["b"] = "high"
        output = summarize_interaction(frame, "test", ["a", "b"])
        self.assertTrue(output["sample_status"].eq("descriptive_insufficient").all())

    def test_current_data_do_not_select_historical_thresholds(self) -> None:
        historical_dates = pd.date_range("2020-01-01", periods=100, freq="D")
        base_values = pd.Series(np.arange(100, dtype=float))
        base_buckets, base_edges = assign_historical_quantiles(base_values, pd.Series(historical_dates), 5)
        extended_values = pd.concat([base_values, pd.Series([1_000_000.0])], ignore_index=True)
        extended_dates = pd.Series(list(historical_dates) + [pd.Timestamp("2026-01-01")])
        extended_buckets, extended_edges = assign_historical_quantiles(extended_values, extended_dates, 5)
        self.assertEqual(base_edges, extended_edges)
        pd.testing.assert_series_equal(
            base_buckets.reset_index(drop=True), extended_buckets.iloc[:100].reset_index(drop=True)
        )

    def test_fdr_is_deterministic(self) -> None:
        values = pd.Series([0.04, 0.001, 0.03, np.nan, 0.20])
        first = benjamini_hochberg(values)
        second = benjamini_hochberg(values)
        pd.testing.assert_series_equal(first, second)


class NaturalGasFundamentalOutputTests(unittest.TestCase):
    def test_required_output_columns(self) -> None:
        evidence = pd.read_csv(RESULT_DIR / "ng_fundamental_evidence_table.csv")
        snapshot = pd.read_csv(RESULT_DIR / "ng_current_fundamental_snapshot.csv")
        validate_required_columns(evidence, REQUIRED_EVIDENCE_COLUMNS, "evidence")
        validate_required_columns(snapshot, REQUIRED_SNAPSHOT_COLUMNS, "snapshot")

    def test_no_pseudo_replicated_output_observations(self) -> None:
        storage = pd.read_csv(RESULT_DIR / "ng_storage_panel.csv")
        production = pd.read_csv(RESULT_DIR / "ng_production_panel.csv")
        lng = pd.read_csv(RESULT_DIR / "ng_lng_panel.csv")
        cftc = pd.read_csv(RESULT_DIR / "ng_cftc_panel.csv")
        self.assertFalse(storage["release_date"].duplicated().any())
        self.assertFalse(production["period"].duplicated().any())
        self.assertFalse(lng["period"].duplicated().any())
        self.assertFalse(cftc["release_date"].duplicated().any())

    def test_enso_is_context_only(self) -> None:
        enso = pd.read_csv(RESULT_DIR / "ng_enso_current.csv")
        relationships = pd.read_csv(RESULT_DIR / "ng_fundamental_relationships.csv")
        self.assertIn("context only", enso.iloc[0]["contextual_implication"])
        self.assertFalse(relationships["block"].eq("enso").any())

    def test_gulf_risk_not_mixed_into_historical_weather(self) -> None:
        weather = pd.read_csv(RESULT_DIR / "ng_weather_historical.csv", nrows=1)
        self.assertFalse(any("gulf" in column.lower() or "hurricane" in column.lower() for column in weather.columns))

    def test_global_lng_context_is_explicitly_partial_without_fabricated_value(self) -> None:
        snapshot = pd.read_csv(RESULT_DIR / "ng_current_fundamental_snapshot.csv")
        row = snapshot.loc[snapshot["block"].eq("global_lng_context")].iloc[0]
        self.assertEqual(row["status"], "PARTIAL")
        self.assertTrue(pd.isna(row["value"]))

    def test_no_secret_values_in_tracked_prompt2_text_outputs(self) -> None:
        secrets = [os.environ.get("FRED_API_KEY"), os.environ.get("EIA_API_KEY")]
        secrets = [value for value in secrets if value]
        paths = [
            *RESULT_DIR.glob("*.csv"),
            PROJECT_ROOT / "analysis" / "ng" / "PART2_NG_FUNDAMENTALS_WEATHER.md",
            PROJECT_ROOT / "analysis" / "ng" / "handoff_prompt2.json",
            PROJECT_ROOT / "scripts" / "build_ng_fundamentals_part2.py",
            PROJECT_ROOT / "src" / "analysis" / "ng_fundamentals.py",
        ]
        for path in paths:
            content = path.read_text(encoding="utf-8", errors="ignore")
            for secret in secrets:
                self.assertNotIn(secret, content, msg=f"Secret value found in {path}")

    def test_seasonality_has_required_month_week_and_phase_buckets(self) -> None:
        seasonality = pd.read_csv(RESULT_DIR / "ng_seasonality.csv")
        self.assertTrue({"calendar_month", "week_of_year", "season_phase"}.issubset(set(seasonality["bucket_type"])))
        month_buckets = set(seasonality.loc[seasonality["bucket_type"].eq("calendar_month"), "bucket"].astype(int))
        self.assertTrue({10, 11}.issubset(month_buckets))


if __name__ == "__main__":
    unittest.main()
