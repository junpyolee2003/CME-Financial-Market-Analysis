from datetime import date
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from src.nq.data import (
    DEFAULT_CONFIG,
    NQSourceSpec,
    build_inventory,
    load_source_specs,
    validate_inventory,
)


class NQDataTests(unittest.TestCase):
    def test_source_config_and_auxiliary_nq_permissions(self) -> None:
        specs, _ = load_source_specs(DEFAULT_CONFIG)
        auxiliary = specs["NQ_CONTINUOUS_YAHOO"]
        self.assertEqual(auxiliary.source_tier, "Tier 4")
        self.assertFalse(auxiliary.backtest_allowed)
        self.assertFalse(auxiliary.live_signal_allowed)
        self.assertEqual(auxiliary.availability_status, "AVAILABLE_BUT_INSUFFICIENT")

    def test_malformed_source_is_rejected_in_inventory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "bad.csv"
            path.write_text("wrong,columns\n1,2\n", encoding="utf-8")
            spec = NQSourceSpec(
                series_id="BAD", name="Bad", provider="test", symbol="BAD",
                category="test", frequency="D", source_tier="Tier 1",
                start_date=date(2020, 1, 1), date_column="date", value_column="value",
                max_age_business_days=2, critical=True, backtest_allowed=False,
                live_signal_allowed=False, release_aware=False,
                availability_status="AVAILABLE", collection_mode="existing",
                notes="test", file_path=path,
            )
            inventory, flags, _ = build_inventory({"BAD": spec}, {"catalog_requirements": {}}, as_of=date(2025, 6, 30))
            self.assertEqual(inventory.iloc[0].freshness_status, "INVALID")
            self.assertTrue(flags.flag.eq("MALFORMED_SOURCE").any())

    def test_inventory_schema_and_unique_series(self) -> None:
        specs, config = load_source_specs(DEFAULT_CONFIG)
        inventory, _, _ = build_inventory(specs, config, as_of=date(2026, 9, 23))
        self.assertEqual(validate_inventory(inventory), [])
        self.assertFalse(inventory.series_id.duplicated().any())
        self.assertIn("NQ_INDIVIDUAL_CONTRACTS", set(inventory.series_id))
        contract = inventory.loc[inventory.series_id.eq("NQ_INDIVIDUAL_CONTRACTS")].iloc[0]
        self.assertEqual(contract.availability_status, "LICENSED_REQUIRED")
        self.assertEqual(contract.freshness_status, "BLOCKED")

    def test_inventory_generation_is_deterministic(self) -> None:
        specs, config = load_source_specs(DEFAULT_CONFIG)
        first, first_flags, first_freshness = build_inventory(specs, config, as_of=date(2026, 9, 23))
        second, second_flags, second_freshness = build_inventory(specs, config, as_of=date(2026, 9, 23))
        pd.testing.assert_frame_equal(first, second)
        pd.testing.assert_frame_equal(first_flags, second_flags)
        pd.testing.assert_frame_equal(first_freshness, second_freshness)


if __name__ == "__main__":
    unittest.main()
