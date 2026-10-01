"""Validate NQ Part 0 availability, freshness, metadata, and source quality."""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
import sys

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.data import DEFAULT_CONFIG, build_inventory, load_source_specs, validate_inventory


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Inspect NQ Part 0 source and quality status; produces no signal."
    )
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    specs, config = load_source_specs(args.config.resolve())
    inventory, flags, freshness = build_inventory(specs, config, as_of=args.as_of)
    problems = validate_inventory(inventory)
    errors = flags.loc[flags["severity"].eq("ERROR")] if not flags.empty else flags
    critical = inventory.loc[
        inventory["critical"]
        & ~inventory["freshness_status"].isin(["OK", "REUSED_CATALOG"]),
        ["series_id", "freshness_status", "availability_status", "notes"],
    ]
    print(f"NQ Part 0 validation as-of {args.as_of.isoformat()}")
    print(f"Inventory rows: {len(inventory)}")
    print(f"Availability: {inventory['availability_status'].value_counts().to_dict()}")
    print(f"Freshness: {freshness['status'].value_counts().to_dict()}")
    print(f"Quality flags: {len(flags)} ({len(errors)} errors)")
    if not critical.empty:
        print("Critical unresolved sources:")
        for row in critical.itertuples(index=False):
            print(f"- {row.series_id}: {row.freshness_status} / {row.availability_status}")
    if problems:
        print("Inventory failures:")
        for problem in problems:
            print(f"- {problem}")
    if not errors.empty:
        print("Quality errors:")
        for row in errors.head(20).itertuples(index=False):
            print(f"- {row.series_id}: {row.flag}: {row.message}")
    result = "INVALID" if problems or not errors.empty else "PARTIAL" if not critical.empty else "OK"
    print(f"Validation result: {result}")
    print("Directional output generated: False")
    return 1 if result == "INVALID" else 0


if __name__ == "__main__":
    raise SystemExit(main())
