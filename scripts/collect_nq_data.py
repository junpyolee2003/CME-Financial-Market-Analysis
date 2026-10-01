"""Collect supported NQ Part 0 sources and write an immutable run."""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.data import DEFAULT_CONFIG, run_collection


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Refresh supported NQ Part 0 data; never generates an investment signal."
    )
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--run-id", help="Optional immutable run identifier for controlled operations/tests")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    run_dir, inventory = run_collection(
        as_of=args.as_of,
        config_path=args.config.resolve(),
        run_id=args.run_id,
    )
    counts = inventory["availability_status"].value_counts().to_dict()
    freshness = inventory["freshness_status"].value_counts().to_dict()
    print(f"NQ Part 0 run: {run_dir.relative_to(ROOT)}")
    print(f"Inventory: analysis/nq/inputs/nq_data_inventory.csv ({len(inventory)} rows)")
    print(f"Availability: {counts}")
    print(f"Freshness: {freshness}")
    print("Directional output generated: False")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
