"""Run NQ Part 3 Pass 2 market-driver relationship research."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.market_driver_relationship import DEFAULT_CONFIG, run_part3_pass2


def main() -> int:
    parser = argparse.ArgumentParser(description="Run governed NQ Part 3 Pass 2 empirical research.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    result = run_part3_pass2(config_path=args.config)
    handoff = result["handoff"]
    print(f"Status: {handoff['status']}")
    print(f"Available primary features: {handoff['primary_feature_count_available']}")
    print(f"Reliable primary tests: {handoff['reliable_primary_test_count']}")
    print(f"Global FDR-significant: {handoff['global_fdr_significant_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
