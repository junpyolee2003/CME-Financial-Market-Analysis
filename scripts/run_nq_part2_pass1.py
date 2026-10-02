"""Run NQ Part 2 Pass 1 data, event, PIT, and live-provider audit."""

import argparse
from datetime import date
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.part2_audit import run_part2_pass1


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Part 2 Pass 1 only; no statistical relationship study.")
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    result = run_part2_pass1(as_of=args.as_of)
    handoff = result["handoff"]
    print(f"Part 2 Pass 1 status: {handoff['status']}")
    print(f"Current NDX constituents: {handoff['current_ndx_constituent_count']}")
    print(f"SEC company coverage: {handoff['sec_company_coverage_pct']:.1f}%")
    print(f"Finnhub: {handoff['finnhub_entitlement_status']}")
    print(f"Yahoo NQ: {handoff['yahoo_nq_status']}")
    print(f"Ready for Part 2 Pass 2: {handoff['ready_for_part2_pass2']}")
    print("Predictive/statistical study performed: False")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
