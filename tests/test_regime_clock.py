import unittest

from src.regime.clock import classify_point, classify_records


class ClassifyPointTests(unittest.TestCase):
    def test_all_four_quadrants(self) -> None:
        cases = {
            (1.0, 1.0): ("G+_I+", "Reflation"),
            (1.0, -1.0): ("G+_I-", "Goldilocks_Disinflation"),
            (-1.0, 1.0): ("G-_I+", "Stagflation_Pressure"),
            (-1.0, -1.0): ("G-_I-", "Disinflationary_Slowdown"),
        }
        for values, expected in cases.items():
            with self.subTest(values=values):
                reading = classify_point(*values)
                self.assertEqual(
                    (reading.quadrant_code, reading.macro_clock), expected
                )

    def test_zero_is_rising(self) -> None:
        reading = classify_point(0.0, 0.0)
        self.assertEqual(reading.quadrant_code, "G+_I+")

    def test_warning_band_does_not_change_label(self) -> None:
        reading = classify_point(-0.05, 0.80, warning_band=0.10)
        self.assertEqual(reading.macro_clock, "Stagflation_Pressure")
        self.assertTrue(reading.near_boundary)

    def test_non_finite_values_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            classify_point(float("nan"), 0.1)

    def test_negative_warning_band_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            classify_point(0.1, 0.1, warning_band=-0.1)


class ClassifyRecordsTests(unittest.TestCase):
    def test_preserves_input_fields(self) -> None:
        result = classify_records(
            [
                {
                    "date": "2026-09-23",
                    "Growth_Momentum": 0.287921,
                    "Inflation_Momentum": -0.463535,
                }
            ]
        )
        self.assertEqual(result[0]["date"], "2026-09-23")
        self.assertEqual(result[0]["Macro_Clock"], "Goldilocks_Disinflation")
        self.assertFalse(result[0]["Clock_Near_Boundary"])


if __name__ == "__main__":
    unittest.main()
