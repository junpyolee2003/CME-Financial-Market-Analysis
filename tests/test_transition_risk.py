import unittest

from src.regime.transition import (
    assess_transition_point,
    assess_transition_records,
)


class TransitionRiskTests(unittest.TestCase):
    def test_disagreement_is_high(self) -> None:
        reading = assess_transition_point("A", "B", 0.40, 0.40)
        self.assertEqual(reading.transition_risk, "High")
        self.assertEqual(reading.transition_drivers, "engine_disagreement")

    def test_agreement_with_weak_margin_is_elevated(self) -> None:
        reading = assess_transition_point("A", "A", 0.40, 0.01)
        self.assertEqual(reading.transition_risk, "Elevated")
        self.assertTrue(reading.economic_weak_margin)

    def test_agreement_with_strong_margins_is_low(self) -> None:
        reading = assess_transition_point("A", "A", 0.10, 0.02)
        self.assertEqual(reading.transition_risk, "Low")
        self.assertEqual(reading.transition_drivers, "none")

    def test_latest_snapshot(self) -> None:
        output = assess_transition_records(
            [
                {
                    "date": "2026-09-23",
                    "KMeans_Macro_Regime": "High_Inflation_Slowdown",
                    "Economic_Engine_Regime": "High_Inflation_Slowdown",
                    "KMeans_Confidence": 0.331008,
                    "Economic_Confidence": 0.001390,
                }
            ]
        )
        self.assertEqual(output[0]["Transition_Risk"], "Elevated")
        self.assertEqual(output[0]["Transition_Drivers"], "weak_economic_margin")


if __name__ == "__main__":
    unittest.main()
