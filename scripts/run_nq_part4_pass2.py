"""Run NQ Part 4 Pass 2 technical relationship research."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.technical_relationship import DEFAULT_CONFIG, run_part4_pass2


def main() -> int:
    parser = argparse.ArgumentParser(description="Run governed NQ Part 4 Pass 2 research.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    result = run_part4_pass2(args.config)
    handoff = result["handoff"]
    print(f"Status: {handoff['status']}")
    print(f"Primary tests: {handoff['technical_primary_test_count']}")
    print(f"Reliable primary tests: {handoff['technical_reliable_test_count']}")
    print(f"Global FDR-significant: {handoff['technical_global_fdr_significant_count']}")
    print(f"Options research: {handoff['options_empirical_research_status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
