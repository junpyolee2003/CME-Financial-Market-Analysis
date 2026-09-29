from datetime import date
import unittest

import pandas as pd

from src.operations.regime_pipeline import append_after_frozen, effective_snapshot_date


class RegimePipelineTests(unittest.TestCase):
    def test_extension_cannot_replace_frozen_history(self) -> None:
        base = pd.DataFrame(
            {
                "Series": ["X", "X"],
                "Reference_Date": pd.to_datetime(["2026-09-22", "2026-09-23"]),
                "Value": [1.0, 2.0],
                "Native_Frequency": ["D", "D"],
                "Source": ["frozen", "frozen"],
            }
        )
        extension = pd.DataFrame(
            {
                "Series": ["X", "X"],
                "Reference_Date": pd.to_datetime(["2026-09-23", "2026-09-24"]),
                "Value": [99.0, 3.0],
                "Native_Frequency": ["D", "D"],
                "Source": ["provider", "provider"],
            }
        )
        result = append_after_frozen(base, extension)
        self.assertEqual(result.loc[result["Reference_Date"] == pd.Timestamp("2026-09-23"), "Value"].item(), 2.0)
        self.assertEqual(result.loc[result["Reference_Date"] == pd.Timestamp("2026-09-24"), "Value"].item(), 3.0)

    def test_effective_date_uses_latest_healthy_market_observation(self) -> None:
        status = {
            "market": pd.DataFrame(
                {"end_date": ["2026-09-24", "2026-09-25", "2026-09-25"]}
            )
        }
        self.assertEqual(
            effective_snapshot_date(status, date(2026, 9, 27)),
            date(2026, 9, 25),
        )


class FrozenOverlayRegressionTests(unittest.TestCase):
    def test_cached_intermediate_still_gets_exact_missing_rows(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch
        from src.operations.regime_pipeline import load_frozen_reference
        with TemporaryDirectory() as directory:
            path = Path(directory) / "base.csv"
            pd.DataFrame({"Series": ["MACRO", "DAILY"], "Reference_Date": ["2020-01-01"] * 2,
                          "Value": [99.0, 7.0], "Native_Frequency": ["M", "D"], "Source": ["base"] * 2}).to_csv(path, index=False)
            frozen = pd.DataFrame({"Series": ["MACRO"] * 2, "Reference_Date": pd.to_datetime(["2020-01-01", "2020-02-01"]),
                                   "Value": [1.0, float("nan")], "Native_Frequency": ["M"] * 2, "Source": ["frozen"] * 2})
            overlay = SimpleNamespace(FROZEN_MACRO_SERIES={"MACRO"}, load_frozen_macro=lambda: frozen)
            config = SimpleNamespace(paths={"frozen_inputs": path})
            with patch("src.operations.regime_pipeline._load_script", return_value=overlay):
                result = load_frozen_reference(config)
            macro = result.loc[result.Series == "MACRO"]
            self.assertEqual(len(macro), 2)
            self.assertEqual(macro.Value.iloc[0], 1.0)
            self.assertTrue(pd.isna(macro.Value.iloc[1]))
            self.assertEqual(result.loc[result.Series == "DAILY", "Value"].item(), 7.0)


if __name__ == "__main__":
    unittest.main()
