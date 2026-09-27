from datetime import date
import unittest

import pandas as pd

from src.operations.alfred_calendar import (
    AlfredSeriesSpec,
    build_calendar,
    build_first_release,
    period_end,
    overlap_differences,
    stitch_calendar,
)


class CalendarDerivationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.spec = AlfredSeriesSpec("TEST", "M", "08:30 ET")
        self.releases = pd.DataFrame(
            {
                "realtime_start": [
                    "2020-01-15",
                    "2026-02-10",
                    "2026-03-10",
                    "2026-03-10",
                ],
                "date": [
                    "2019-01-01",
                    "2026-01-01",
                    "2026-01-01",
                    "2026-02-01",
                ],
                "value": [100.0, 200.0, 201.0, "."],
            }
        )

    def test_period_end_rules(self) -> None:
        self.assertEqual(
            period_end(pd.Timestamp("2026-01-01"), "M"),
            pd.Timestamp("2026-01-31"),
        )
        self.assertEqual(
            period_end(pd.Timestamp("2026-01-01"), "Q"),
            pd.Timestamp("2026-03-31"),
        )
        self.assertEqual(
            period_end(pd.Timestamp("2026-01-03"), "W"),
            pd.Timestamp("2026-01-03"),
        )

    def test_calendar_skips_unreleased_and_records_revision(self) -> None:
        result = build_calendar(
            self.spec,
            self.releases,
            collected_at="2026-03-11T00:00:00+00:00",
        )
        self.assertEqual(result["date"].tolist(), ["2019-01-01", "2026-01-01"])
        current = result.iloc[-1]
        self.assertEqual(current["first_release_date"], "2026-02-10")
        self.assertEqual(current["revision_1_date"], "2026-03-10")
        self.assertEqual(current["revision_1_value"], 201.0)
        self.assertEqual(current["n_revisions"], 1)
        self.assertTrue(current["is_true_first_release"])

    def test_first_release_omits_missing_value_period(self) -> None:
        result = build_first_release(self.releases)
        self.assertEqual(result["date"].tolist(), ["2019-01-01", "2026-01-01"])


class CalendarStitchTests(unittest.TestCase):
    def test_baseline_wins_overlap_and_new_period_is_appended(self) -> None:
        baseline = pd.DataFrame(
            [
                {
                    "series_id": "TEST",
                    "date": "2026-01-01",
                    "first_release_date": "2026-02-10",
                    "first_release_value": 200.0,
                    "revision_1_date": "",
                    "revision_1_value": None,
                    "last_revision_date": "",
                    "n_revisions": 0,
                    "latest_value": 200.0,
                    "revision_to_latest": 0.0,
                    "release_lag_days": 10,
                    "is_true_first_release": True,
                    "release_time_note": "08:30 ET",
                    "collected_at": "baseline",
                }
            ]
        )
        provider = pd.concat(
            [
                baseline.assign(first_release_value=999.0, collected_at="new"),
                baseline.assign(
                    date="2026-02-01",
                    first_release_date="2026-03-10",
                    first_release_value=201.0,
                    collected_at="new",
                ),
            ],
            ignore_index=True,
        )
        stitched, new_rows = stitch_calendar(baseline, provider)
        self.assertEqual(stitched["first_release_value"].tolist(), [200.0, 201.0])
        self.assertEqual(new_rows["date"].tolist(), ["2026-02-01"])
        self.assertEqual(new_rows.iloc[0]["calendar_layer"], "operational_extension")

    def test_overlap_audit_treats_blank_and_nan_as_same(self) -> None:
        baseline = self._calendar_row(revision_1_date=float("nan"))
        provider = self._calendar_row(revision_1_date="")
        self.assertTrue(overlap_differences(baseline, provider).empty)

    def test_overlap_audit_keeps_real_value_change(self) -> None:
        baseline = self._calendar_row(first_release_value=200.0)
        provider = self._calendar_row(first_release_value=201.0)
        self.assertEqual(len(overlap_differences(baseline, provider)), 1)

    @staticmethod
    def _calendar_row(**overrides: object) -> pd.DataFrame:
        row = {
            "series_id": "TEST",
            "date": "2026-01-01",
            "first_release_date": "2026-02-10",
            "first_release_value": 200.0,
            "revision_1_date": "",
            "revision_1_value": None,
            "last_revision_date": "",
            "n_revisions": 0,
            "latest_value": 200.0,
            "revision_to_latest": 0.0,
            "release_lag_days": 10,
            "is_true_first_release": True,
            "release_time_note": "08:30 ET",
            "collected_at": "baseline",
        }
        row.update(overrides)
        return pd.DataFrame([row])


if __name__ == "__main__":
    unittest.main()
