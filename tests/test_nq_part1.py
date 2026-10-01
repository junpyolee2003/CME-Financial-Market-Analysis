from datetime import date
from pathlib import Path
import tempfile
import unittest

import numpy as np
import pandas as pd

from src.nq.macro_relationship import (
    DEFAULT_CONFIG,
    EXPECTED_LABEL_COUNTS,
    Part1Error,
    REQUIRED_HORIZONS,
    benjamini_hochberg,
    estimate_hac_effects,
    file_sha256,
    load_part1_config,
    mark_regime_transitions,
    run_part1,
    summarize_distributions,
)


ROOT = Path(__file__).resolve().parents[1]


class NQPart1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        target = Path(cls.temporary.name)
        cls.frozen_paths = [
            ROOT / "config/regime_baseline_v2.yaml",
            ROOT / "analysis/snapshots/frozen_monthly_regimes_2009_2025.csv",
            ROOT / "analysis/snapshots/frozen_regime_runs_2009_2025.csv",
        ]
        cls.before_hashes = {path: file_sha256(path) for path in cls.frozen_paths}
        cls.result = run_part1(
            price_mode="provisional_auxiliary",
            config_path=DEFAULT_CONFIG,
            output_dir=target / "results",
            report_path=target / "report.md",
            bootstrap_iterations=40,
            run_timestamp="2026-10-01T00:00:00+00:00",
        )
        cls.after_hashes = {path: file_sha256(path) for path in cls.frozen_paths}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    def test_research_sample_excludes_all_2026_outcomes(self) -> None:
        observations = self.result["observations"]
        exits = pd.to_datetime(observations["exit_date"], errors="coerce")
        self.assertFalse(exits.dt.year.ge(2026).any())
        self.assertTrue(observations["signal_date"].dt.year.le(2025).all())
        self.assertEqual(self.result["manifest"]["research_end"], "2025-12-31")

    def test_all_required_horizons_and_regime_counts_are_preserved(self) -> None:
        observations = self.result["observations"]
        self.assertEqual(tuple(sorted(observations["horizon_days"].unique())), REQUIRED_HORIZONS)
        counts = observations.loc[observations["horizon_days"].eq(1), "regime"].value_counts().to_dict()
        self.assertEqual(counts, EXPECTED_LABEL_COUNTS)
        self.assertEqual(len(observations), 194 * len(REQUIRED_HORIZONS))

    def test_nominal_cluster_ids_do_not_enter_inference(self) -> None:
        observations = self.result["observations"].copy()
        first, _ = estimate_hac_effects(observations, min_inference_n=20, confidence_level=0.95, fdr_alpha=0.05, hac_max_lags=1)
        observations["cluster_nominal_id"] = 100 - observations["cluster_nominal_id"]
        second, _ = estimate_hac_effects(observations, min_inference_n=20, confidence_level=0.95, fdr_alpha=0.05, hac_max_lags=1)
        pd.testing.assert_frame_equal(first, second)
        self.assertNotIn("cluster_nominal_id", first.columns)

    def test_low_sample_regime_inference_is_flagged(self) -> None:
        effects = self.result["effects"]
        low = effects.loc[effects["regime"].eq("Overheating_Late_Expansion")]
        self.assertEqual(len(low), len(REQUIRED_HORIZONS))
        self.assertTrue(low["sample_status"].eq("LOW_SAMPLE").all())
        self.assertFalse(low["significance_reliable"].any())

    def test_all_hac_rows_use_configured_monthly_lag(self) -> None:
        config = load_part1_config(DEFAULT_CONFIG)
        self.assertEqual(config["inference"]["hac_max_lags_monthly"], 1)
        self.assertNotIn("hac_max_lag_rule", config["inference"])
        self.assertTrue(self.result["effects"]["hac_max_lags"].eq(1).all())
        source = (ROOT / "src/nq/macro_relationship.py").read_text(encoding="utf-8")
        self.assertNotIn("horizon_minus_one", source)

    def test_bh_fdr_is_deterministic_and_monotone(self) -> None:
        values = [0.01, 0.04, 0.03, 0.002, np.nan]
        first = benjamini_hochberg(values)
        second = benjamini_hochberg(values)
        np.testing.assert_allclose(first, second, equal_nan=True)
        order = np.argsort(np.asarray(values[:4]))
        self.assertTrue(np.diff(first[:4][order]).min() >= 0)

    def test_transition_month_detection_uses_run_boundaries(self) -> None:
        frame = pd.DataFrame(
            {
                "date": pd.to_datetime(["2020-01-31", "2020-02-28", "2020-03-31", "2020-04-30"]),
                "run_id": [0, 0, 1, 1],
                "regime": ["A", "A", "B", "B"],
            }
        )
        marked = mark_regime_transitions(frame)
        self.assertEqual(marked["transition_status"].tolist(), ["stable_month", "stable_month", "transition_month", "stable_month"])
        self.assertEqual(marked.loc[2, "from_regime"], "A")
        self.assertEqual(marked.loc[2, "to_regime"], "B")

    def test_roll_sensitivity_samples_are_nested(self) -> None:
        sensitivity = self.result["sensitivity"]
        self.assertEqual(set(sensitivity["sample"]), {"ALL", "EXCLUDE_RETURN_SUSPECTS", "EXCLUDE_RETURN_OR_VOLUME_SUSPECTS"})
        pivot = sensitivity.pivot(index=["horizon_days", "regime"], columns="sample", values="n_total")
        self.assertTrue((pivot["EXCLUDE_RETURN_SUSPECTS"] <= pivot["ALL"]).all())
        self.assertTrue((pivot["EXCLUDE_RETURN_OR_VOLUME_SUSPECTS"] <= pivot["EXCLUDE_RETURN_SUSPECTS"]).all())

    def test_yahoo_outputs_preserve_research_and_pnl_policy(self) -> None:
        observations = self.result["observations"]
        handoff = self.result["handoff"]
        manifest = self.result["manifest"]
        self.assertEqual(set(observations["price_source"]), {"Yahoo NQ=F"})
        self.assertEqual(set(observations["research_status"]), {"PROVISIONAL"})
        self.assertFalse(observations["authoritative"].any())
        self.assertTrue(handoff["ready_for_part2"])
        self.assertFalse(handoff["requires_authoritative_rerun"])
        self.assertTrue(handoff["valid_for_research_relationships"])
        self.assertFalse(handoff["valid_for_exact_futures_pnl"])
        self.assertTrue(handoff["individual_contract_validation_deferred_to_part6"])
        self.assertEqual(handoff["research_framework_status"], "COMPLETE_FOR_PARTS_1_TO_5")
        self.assertEqual(manifest["price_column"], "Close")
        self.assertTrue(manifest["valid_for_research_relationships"])
        self.assertFalse(manifest["valid_for_exact_futures_pnl"])
        self.assertTrue(manifest["individual_contract_validation_deferred_to_part6"])

    def test_path_excursions_include_zero_at_entry(self) -> None:
        valid = self.result["observations"].dropna(
            subset=["maximum_adverse_excursion", "maximum_favorable_excursion"]
        )
        self.assertTrue(valid["maximum_adverse_excursion"].le(0).all())
        self.assertTrue(valid["maximum_favorable_excursion"].ge(0).all())

    def test_authoritative_mode_refuses_missing_contract_data(self) -> None:
        with self.assertRaisesRegex(Part1Error, "Yahoo fallback is prohibited"):
            run_part1(price_mode="authoritative_contracts", bootstrap_iterations=1)

    def test_core_distribution_output_is_deterministic(self) -> None:
        kwargs = {
            "bootstrap_iterations": 40,
            "bootstrap_confidence": 0.95,
            "bootstrap_seed": 20261001,
        }
        first = summarize_distributions(self.result["observations"], **kwargs)
        second = summarize_distributions(self.result["observations"], **kwargs)
        pd.testing.assert_frame_equal(first, second)

    def test_part1_does_not_modify_frozen_macro_files(self) -> None:
        self.assertEqual(self.before_hashes, self.after_hashes)

    def test_research_end_cannot_be_silently_changed(self) -> None:
        with self.assertRaisesRegex(Part1Error, "must remain preregistered"):
            run_part1(
                price_mode="provisional_auxiliary",
                research_end=date(2025, 6, 30),
                bootstrap_iterations=1,
            )


if __name__ == "__main__":
    unittest.main()
