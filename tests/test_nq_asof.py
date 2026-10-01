from datetime import date
import unittest

import pandas as pd

from src.nq.data import backward_asof_join, filter_as_of
from src.nq.quality import validate_generic


class NQAsOfTests(unittest.TestCase):
    def test_asof_excludes_future_observation_and_future_release(self) -> None:
        frame = pd.DataFrame(
            {
                "reference_period": ["2025-05-01", "2025-06-01", "2025-07-01"],
                "release_date": ["2025-06-10", "2025-07-10", "2025-08-10"],
                "value": [1, 2, 3],
            }
        )
        result = filter_as_of(frame, as_of=date(2025, 6, 30), observation_column="reference_period", available_at_column="release_date")
        self.assertEqual(result.value.tolist(), [1])

    def test_missing_available_at_column_fails_closed(self) -> None:
        frame = pd.DataFrame({"date": ["2025-01-01"], "value": [1]})
        with self.assertRaisesRegex(ValueError, "available-at"):
            filter_as_of(frame, as_of=date(2025, 6, 30), observation_column="date", available_at_column="release_date")

    def test_backward_asof_never_uses_later_release(self) -> None:
        sessions = pd.DataFrame({"session": pd.to_datetime(["2025-06-09", "2025-06-10", "2025-06-11"])})
        releases = pd.DataFrame({"available_at": pd.to_datetime(["2025-06-10"]), "value": [7]})
        joined = backward_asof_join(sessions, releases, left_time="session", available_at="available_at")
        self.assertTrue(pd.isna(joined.iloc[0].value))
        self.assertEqual(joined.iloc[1].value, 7)

    def test_quality_check_detects_asof_leakage(self) -> None:
        frame = pd.DataFrame({"date": ["2025-05-01"], "release_date": ["2025-07-01"], "value": [1]})
        flags = validate_generic(frame, series_id="TEST", date_column="date", value_column="value", available_at_column="release_date", as_of=date(2025, 6, 30))
        self.assertTrue(flags.flag.eq("ASOF_LEAKAGE").any())


if __name__ == "__main__":
    unittest.main()
