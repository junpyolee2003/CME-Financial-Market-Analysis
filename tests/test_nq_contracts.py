import unittest

import numpy as np
import pandas as pd

from src.nq.contracts import parse_contract, reconstruct_continuous, sort_contracts


def contract_frame() -> pd.DataFrame:
    dates = pd.to_datetime(["2025-03-10", "2025-03-11", "2025-03-12", "2025-03-13"])
    rows = []
    for index, current_date in enumerate(dates):
        rows.extend(
            [
                {"date": current_date, "contract": "NQH25", "open": 20000 + index, "high": 20010 + index, "low": 19990 + index, "close": 20000 + index, "settlement": 20000 + index, "volume": [1000, 900, 400, 100][index], "open_interest": [3000, 2500, 1000, 100][index], "expiration_date": "2025-03-21"},
                {"date": current_date, "contract": "NQM25", "open": 20100 + 2 * index, "high": 20110 + 2 * index, "low": 20090 + 2 * index, "close": 20100 + 2 * index, "settlement": 20100 + 2 * index, "volume": [200, 500, 1200, 1500][index], "open_interest": [500, 1200, 3500, 4000][index], "expiration_date": "2025-06-20"},
            ]
        )
    return pd.DataFrame(rows)


class NQContractTests(unittest.TestCase):
    def test_contract_parsing_and_ordering_are_deterministic(self) -> None:
        self.assertEqual(parse_contract("NQH25"), (2025, 3))
        unordered = ["NQZ25", "NQH25", "NQU25", "NQM25"]
        self.assertEqual(sort_contracts(unordered), ["NQH25", "NQM25", "NQU25", "NQZ25"])

    def test_volume_roll_is_deterministic_and_traceable(self) -> None:
        first = reconstruct_continuous(contract_frame(), roll_method="volume_roll", adjustment_method="difference_adjusted")
        second = reconstruct_continuous(contract_frame(), roll_method="volume_roll", adjustment_method="difference_adjusted")
        pd.testing.assert_frame_equal(first, second)
        self.assertEqual(first.roll_flag.sum(), 1)
        roll = first.loc[first.roll_flag].iloc[0]
        self.assertEqual(roll.roll_from, "NQH25")
        self.assertEqual(roll.roll_to, "NQM25")
        self.assertFalse(first.date.duplicated().any())

    def test_open_interest_roll_does_not_move_backward(self) -> None:
        result = reconstruct_continuous(contract_frame(), roll_method="open_interest_roll", adjustment_method="unadjusted")
        order = {"NQH25": 0, "NQM25": 1}
        ranks = result.active_contract.map(order)
        self.assertTrue(ranks.is_monotonic_increasing)

    def test_fixed_days_roll_uses_source_expiration(self) -> None:
        frame = contract_frame()
        result = reconstruct_continuous(
            frame,
            roll_method="fixed_days_before_expiry",
            adjustment_method="unadjusted",
            fixed_days_before_expiry=8,
        )
        self.assertTrue(result.roll_flag.any())
        self.assertEqual(result.loc[result.roll_flag, "roll_to"].iloc[0], "NQM25")

    def test_roll_gap_is_not_market_return(self) -> None:
        result = reconstruct_continuous(contract_frame(), roll_method="volume_roll", adjustment_method="difference_adjusted")
        roll = result.loc[result.roll_flag].iloc[0]
        expected_same_contract = 20104 / 20102 - 1
        self.assertAlmostEqual(roll.market_return, expected_same_contract)
        self.assertGreater(abs(roll.roll_gap), 50)
        self.assertLess(abs(roll.market_return), 0.01)

    def test_ratio_adjustment_requires_positive_prices(self) -> None:
        frame = contract_frame()
        frame.loc[(frame.contract.eq("NQM25")) & frame.date.eq(pd.Timestamp("2025-03-12")), "close"] = -1
        with self.assertRaises(ValueError):
            reconstruct_continuous(frame, roll_method="volume_roll", adjustment_method="ratio_adjusted")

    def test_missing_expiration_is_never_invented(self) -> None:
        frame = contract_frame().drop(columns="expiration_date")
        with self.assertRaisesRegex(ValueError, "expiration_date"):
            reconstruct_continuous(frame, roll_method="volume_roll", adjustment_method="unadjusted")


if __name__ == "__main__":
    unittest.main()
