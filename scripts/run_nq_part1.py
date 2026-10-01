"""Run NQ Part 1 frozen Macro Regime relationship research."""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.macro_relationship import DEFAULT_CONFIG, Part1Error, run_part1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run descriptive NQ Part 1 research; never emits a trading recommendation."
    )
    parser.add_argument(
        "--price-mode",
        required=True,
        choices=("provisional_auxiliary", "authoritative_contracts"),
    )
    parser.add_argument("--research-end", type=date.fromisoformat)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        result = run_part1(
            price_mode=args.price_mode,
            research_end=args.research_end,
            config_path=args.config.resolve(),
        )
    except Part1Error as exc:
        print(f"NQ Part 1 failed: {exc}", file=sys.stderr)
        return 2
    observations = result["observations"]
    print(f"NQ Part 1 output: {result['output_dir'].relative_to(ROOT)}")
    print(f"Price source: {result['manifest']['price_source']}")
    print(f"Authoritative: {result['manifest']['authoritative']}")
    print(f"Research status: {result['manifest']['research_status']}")
    print(f"Sample end: {result['manifest']['research_end']}")
    print(f"Observation grid: {len(observations)} rows")
    print(f"Valid forward returns: {int(observations['forward_return'].notna().sum())}")
    print("2026 outcomes included: False")
    print("Trading recommendation generated: False")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
