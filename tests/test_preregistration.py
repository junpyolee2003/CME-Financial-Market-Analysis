import csv
from pathlib import Path
import unittest

import yaml

from scripts.validate_preregistration import REQUIRED_LOG_COLUMNS


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class PreregistrationTests(unittest.TestCase):
    def test_frozen_scope_and_no_refit(self) -> None:
        config = yaml.safe_load(
            (PROJECT_ROOT / "config" / "preregistration_v1.yaml").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(config["status"], "frozen")
        self.assertFalse(
            config["regime_inputs"]["allowed_refit_during_competition"]
        )
        self.assertEqual(config["forecast_rule"]["automatic_trade_trigger"], "none")

    def test_log_header_is_registered_schema(self) -> None:
        with (
            PROJECT_ROOT / "analysis" / "preregistration" / "live_forecasts.csv"
        ).open("r", encoding="utf-8-sig", newline="") as handle:
            header = tuple(next(csv.reader(handle)))
        self.assertEqual(header, REQUIRED_LOG_COLUMNS)


if __name__ == "__main__":
    unittest.main()
