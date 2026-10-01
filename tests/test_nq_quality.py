from datetime import date
import unittest

import pandas as pd

from src.nq.quality import freshness_status, has_errors, validate_generic, validate_ohlc


class NQQualityTests(unittest.TestCase):
    def test_missing_contract_columns_are_rejected(self) -> None:
        flags = validate_ohlc(pd.DataFrame({"date": ["2025-01-01"]}))
        self.assertTrue(flags.flag.eq("MISSING_COLUMNS").any())
        self.assertTrue(has_errors(flags))

    def test_ohlc_and_nonnegative_constraints(self) -> None:
        frame = pd.DataFrame(
            [{"date": "2025-01-02", "contract": "NQH25", "open": 100, "high": 90, "low": 95, "close": 110, "settlement": 108, "volume": -1, "open_interest": -2, "expiration_date": "2025-03-21"}]
        )
        flags = validate_ohlc(frame)
        self.assertTrue({"HIGH_CONSTRAINT", "LOW_CONSTRAINT", "NEGATIVE_VOLUME", "NEGATIVE_OPEN_INTEREST"}.issubset(set(flags.flag)))

    def test_duplicate_date_contract_is_flagged_not_deleted(self) -> None:
        row = {"date": "2025-01-02", "contract": "NQH25", "open": 100, "high": 110, "low": 90, "close": 105, "settlement": 104, "volume": 1, "open_interest": 2, "expiration_date": "2025-03-21"}
        frame = pd.DataFrame([row, row])
        flags = validate_ohlc(frame)
        self.assertEqual(flags.flag.eq("DUPLICATE_DATE_CONTRACT").sum(), 2)
        self.assertEqual(len(frame), 2)

    def test_missing_settlement_is_never_replaced_with_close(self) -> None:
        row = {"date": "2025-01-02", "contract": "NQH25", "open": 100, "high": 110, "low": 90, "close": 105, "volume": 1, "open_interest": 2, "expiration_date": "2025-03-21"}
        flags = validate_ohlc(pd.DataFrame([row]))
        self.assertTrue(flags.flag.eq("MISSING_COLUMNS").any())

    def test_invalid_dates_and_values_are_flagged(self) -> None:
        frame = pd.DataFrame({"date": ["bad", "2025-01-02"], "value": ["x", "1"]})
        flags = validate_generic(frame, series_id="TEST", date_column="date", value_column="value")
        self.assertTrue({"INVALID_DATE", "INVALID_VALUE"}.issubset(set(flags.flag)))

    def test_frequency_aware_stale_classification(self) -> None:
        daily = freshness_status(date(2025, 6, 20), date(2025, 6, 30), 2, critical=True)
        weekly = freshness_status(date(2025, 6, 20), date(2025, 6, 30), 10, critical=False)
        self.assertEqual(daily[0], "STALE")
        self.assertEqual(weekly[0], "OK")


if __name__ == "__main__":
    unittest.main()
