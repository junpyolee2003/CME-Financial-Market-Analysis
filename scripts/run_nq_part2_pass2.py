"""Run NQ Part 2 Pass 2 company-fundamental relationship research."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.fundamental_relationship import DEFAULT_CONFIG, run_part2_pass2


def main() -> int:
    parser = argparse.ArgumentParser(description="Run PIT-safe SEC fundamental × NQ relationship research.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    result = run_part2_pass2(config_path=args.config)
    handoff = result["handoff"]
    print(f"Status: {handoff['status']}")
    print(f"Events: {handoff['event_count']}; reliable tests: {handoff['reliable_test_count']}; FDR-significant: {handoff['fdr_significant_count']}")
    if handoff["local_rerun_required"]:
        print("Local rerun required with populated Part 2 Pass 1 SEC outputs.")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
