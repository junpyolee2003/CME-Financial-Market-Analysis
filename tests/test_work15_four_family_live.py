"""Pure four-family voting and model routing regression tests."""
import unittest
import numpy as np
import pandas as pd
from services.trading.bplus.work15.four_family_live import (
    FAMILIES, vote_from_scores, resolve_cases, predict_four_families,
)


class FourFamilyVotesTests(unittest.TestCase):
    def test_three_to_one_long(self):
        r = vote_from_scores(dict(P=[2, 1], PN=[2, 1], PM=[0, 1], PMN=[2, 1]))
        self.assertEqual(r["model_direction"], "LONG")
        self.assertEqual(r["rule"], "FOUR_FAMILY_MAJORITY")

    def test_three_to_one_short(self):
        r = vote_from_scores(dict(P=[0, 1], PN=[0, 1], PM=[2, 1], PMN=[0, 1]))
        self.assertEqual(r["model_direction"], "SHORT")

    def test_two_to_two_score_tiebreak(self):
        r = vote_from_scores(dict(P=[5, 0], PN=[3, 1], PM=[0, 1], PMN=[0, 1]))
        self.assertEqual(r["model_direction"], "LONG")
        self.assertEqual(r["rule"], "FOUR_FAMILY_SCORE_TIEBREAK")

    def test_exact_tie_resolves_by_p_priority(self):
        result = vote_from_scores(dict(P=[1, 0], PN=[1, 0], PM=[0, 1], PMN=[0, 1]))
        self.assertEqual(result["model_direction"], "LONG")
        self.assertEqual(result["rule"], "FOUR_FAMILY_P_PRIORITY_TIEBREAK")

    def test_exact_member_tie_is_binary(self):
        result = vote_from_scores(dict(P=[1, 1], PN=[2, 1], PM=[2, 1], PMN=[0, 1]))
        self.assertEqual(result["votes"]["P"], "LONG")

    def test_missing_or_nonfinite_rejected(self):
        with self.assertRaises(ValueError):
            vote_from_scores(dict(P=[1, 0]))
        with self.assertRaises(ValueError):
            vote_from_scores(dict(P=[np.nan, 0], PN=[1, 0], PM=[1, 0], PMN=[1, 0]))

    def test_frozen_models_actually_run_four_times(self):
        stamp = pd.Timestamp("2026-10-23T20:00:00Z")
        class Fake:
            def __init__(self):
                self.cases = {
                    f"w13_2025H2_linear_{f}_h240":
                        dict(work="work13", fold="2025H2", group=f,
                             horizon=240, task="meta", algorithm="linear")
                    for f in FAMILIES
                }
                self.invoked = []
            def predict(self, cid, frame):
                self.invoked.append(cid)
                return np.array([[2., 1., .8]])
        model = Fake()
        frames = {f: pd.DataFrame({"close": [100]}, index=[stamp]) for f in FAMILIES}
        result = predict_four_families(model, frames)
        self.assertEqual(set(result["votes"]), set(FAMILIES))
        self.assertEqual(len(model.invoked), 4)
        self.assertEqual(result["model_direction"], "LONG")
        self.assertFalse(result["execution_permitted"])


if __name__ == "__main__":
    unittest.main()
