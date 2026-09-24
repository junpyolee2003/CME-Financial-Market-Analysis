"""Validate the precompetition/postcompetition analysis boundary."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
POST_PATH = PROJECT_ROOT / "config" / "postcompetition_scope.yaml"
RETURN_PATH = PROJECT_ROOT / "config" / "conditional_returns_v1.yaml"


def main() -> int:
    post = yaml.safe_load(POST_PATH.read_text(encoding="utf-8"))
    returns = yaml.safe_load(RETURN_PATH.read_text(encoding="utf-8"))

    if post["status"] != "deferred":
        raise ValueError("Postcompetition scope must remain deferred.")
    if post["not_before"] != date(2026, 10, 31):
        raise ValueError("Unexpected postcompetition unlock date.")
    if returns["returns"]["horizons_trading_days"] != [3, 5, 10]:
        raise ValueError("Precompetition horizons must remain 3/5/10 trading days.")
    if post["deferred_work"]["long_horizon_returns"][
        "horizons_trading_days"
    ] != [21, 63]:
        raise ValueError("Postcompetition horizons must remain 21/63 trading days.")
    if post["comparison_policy"]["deep_learning_must_show_incremental_value"] is not True:
        raise ValueError("Deep learning must remain an incremental-value comparison.")

    print("PASS  postcompetition status is deferred")
    print("PASS  unlock date is 2026-10-31")
    print("PASS  precompetition horizons are 3/5/10")
    print("PASS  postcompetition horizons are 21/63")
    print("PASS  baseline-first model comparison")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
