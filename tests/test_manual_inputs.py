from datetime import date
from pathlib import Path
import unittest

import pandas as pd

from src.operations.manual_inputs import (
    ManualSeriesSpec,
    build_manual_status,
    expected_reference_month,
    merge_manual_series,
    nth_us_business_day,
)


def spec() -> ManualSeriesSpec:
    return ManualSeriesSpec(
        series_id="ISM_Manufacturing_PMI",
        name="ISM Manufacturing PMI",
        base_file=Path("manufacturing.xlsx"),
        update_file=Path("pmi_manual_updates.csv"),
        sheet_name="VSCode_Clean",
        date_column="Date",
        value_column="ISM_Manufacturing_PMI",
        release_business_day=1,
        release_time_note="10:00 ET convention; not source metadata",
        valid_min=0.0,
        valid_max=100.0,
    )


class ReleaseRuleTests(unittest.TestCase):
    def test_first_business_day_skips_new_year_holiday(self) -> None:
        self.assertEqual(
            nth_us_business_day(pd.Period("2026-01", freq="M"), 1),
            date(2026, 1, 2),
        )

    def test_reference_month_changes_on_release_business_day(self) -> None:
        self.assertEqual(
            expected_reference_month(date(2026, 9, 28), 1),
            pd.Period("2026-08", freq="M"),
        )
        self.assertEqual(
            expected_reference_month(date(2026, 10, 1), 1),
            pd.Period("2026-09", freq="M"),
        )
        self.assertEqual(
            expected_reference_month(date(2026, 10, 1), 3),
            pd.Period("2026-08", freq="M"),
        )


class ManualSeriesTests(unittest.TestCase):
    def test_update_overlay_replaces_same_month(self) -> None:
        base = pd.DataFrame(
            {
                "Date": ["2026-07-01", "2026-08-01"],
                "ISM_Manufacturing_PMI": [55.6, 54.6],
            }
        )
        updates = pd.DataFrame(
            {
                "Date": ["2026-08-01", "2026-09-01"],
                "ISM_Manufacturing_PMI": [54.7, 53.2],
            }
        )
        merged = merge_manual_series(base, updates, spec())
        self.assertEqual(merged["value"].tolist(), [55.6, 54.7, 53.2])
        self.assertEqual(merged["input_source"].iloc[-1], "manual_update")

    def test_current_august_value_is_ok_on_september_28(self) -> None:
        frame = pd.DataFrame(
            {
                "date": ["2026-08-01"],
                "series_id": ["ISM_Manufacturing_PMI"],
                "name": ["ISM Manufacturing PMI"],
                "value": [54.6],
                "input_source": ["base_workbook"],
            }
        )
        status = build_manual_status(
            frame,
            spec(),
            as_of=date(2026, 9, 28),
            collected_at="2026-09-28T00:00:00+00:00",
        )
        self.assertEqual(status["status"], "ok")
        self.assertTrue(status["eligible_for_regime"])

    def test_missing_september_value_requires_manual_update_in_october(self) -> None:
        frame = pd.DataFrame(
            {
                "date": ["2026-08-01"],
                "series_id": ["ISM_Manufacturing_PMI"],
                "name": ["ISM Manufacturing PMI"],
                "value": [54.6],
                "input_source": ["base_workbook"],
            }
        )
        status = build_manual_status(
            frame,
            spec(),
            as_of=date(2026, 10, 2),
            collected_at="2026-10-02T00:00:00+00:00",
        )
        self.assertEqual(status["status"], "stale")
        self.assertEqual(status["action"], "manual_update_required")
        self.assertFalse(status["eligible_for_regime"])


if __name__ == "__main__":
    unittest.main()
