"""Run NQ Part 4 Pass 1 technical and futures-options infrastructure."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.part4 import DEFAULT_CONFIG, run_part4_pass1


def main() -> int:
    parser = argparse.ArgumentParser(description="Build NQ Part 4 Pass 1 descriptive technical/options state.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument(
        "--refresh-current", action="store_true",
        help="Attempt only configured/entitled current providers; never bypass entitlement or substitute ETF options.",
    )
    args = parser.parse_args()
    result = run_part4_pass1(args.config, refresh_current=args.refresh_current)
    handoff = result["handoff"]
    print(f"Status: {handoff['status']}")
    print(f"Technical daily: {handoff['technical_daily_status']}")
    print(f"Technical weekly: {handoff['technical_weekly_status']}")
    print(f"NQ options: {handoff['nq_options_current_snapshot_status']}")
    print(f"Current NQ chain obtained: {handoff['nq_options_chain_available']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
