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


if __name__ == "__main__":
    unittest.main()
