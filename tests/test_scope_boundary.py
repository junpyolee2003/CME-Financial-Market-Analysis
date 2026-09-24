from datetime import date
from pathlib import Path
import unittest

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class ScopeBoundaryTests(unittest.TestCase):
    def test_postcompetition_scope_is_deferred(self) -> None:
        scope = yaml.safe_load(
            (PROJECT_ROOT / "config" / "postcompetition_scope.yaml").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(scope["status"], "deferred")
        self.assertEqual(scope["not_before"], date(2026, 10, 31))

    def test_long_horizons_remain_postcompetition(self) -> None:
        scope = yaml.safe_load(
            (PROJECT_ROOT / "config" / "postcompetition_scope.yaml").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(
            scope["deferred_work"]["long_horizon_returns"][
                "horizons_trading_days"
            ],
            [21, 63],
        )


if __name__ == "__main__":
    unittest.main()
