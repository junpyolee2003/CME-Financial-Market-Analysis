import unittest

import pandas as pd

from src.analysis.event_study import (
    assign_prior_regime,
    build_surprise_table,
    validate_consensus,
)


class EventStudyTests(unittest.TestCase):
    def test_empty_consensus_is_rejected(self) -> None:
        frame = pd.DataFrame(
            columns=[
                "event_id",
                "reference_period",
                "release_date",
                "release_time_et",
                "measure",
                "actual",
                "consensus",
                "unit",
                "source_url",
                "collected_at",
            ]
        )
        with self.assertRaises(ValueError):
            validate_consensus(frame)

    def test_surprise_uses_same_row_actual_minus_consensus(self) -> None:
        frame = pd.DataFrame(
            [
                {
                    "event_id": "cpi-2026-08",
                    "reference_period": "2026-08-01",
                    "release_date": "2026-09-11",
                    "release_time_et": "08:30",
                    "measure": "headline_mom",
                    "actual": 0.4,
                    "consensus": 0.3,
                    "unit": "percent",
                    "source_url": "https://example.com/source",
                    "collected_at": "2026-09-24",
                }
            ]
        )
        result = build_surprise_table(frame)
        self.assertAlmostEqual(result.iloc[0]["surprise"], 0.1)
        self.assertEqual(result.iloc[0]["surprise_sign"], "positive")

    def test_regime_assignment_is_strictly_prior(self) -> None:
        events = pd.DataFrame({"release_date": ["2026-03-31", "2026-04-15"]})
        regimes = pd.DataFrame(
            {
                "date": pd.to_datetime(["2026-02-27", "2026-03-31"]),
                "regime": ["A", "B"],
            }
        )
        result = assign_prior_regime(events, regimes)
        self.assertEqual(result.iloc[0]["prior_regime"], "A")
        self.assertEqual(result.iloc[1]["prior_regime"], "B")


if __name__ == "__main__":
    unittest.main()
