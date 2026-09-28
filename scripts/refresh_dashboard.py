"""Explicit dashboard refresh; UI reads cache only."""
from pathlib import Path
import sys
from datetime import date
import argparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if sys.stdout:
    sys.stdout.reconfigure(encoding="utf-8")

from src.dashboard.common import load_config
from src.dashboard.jobs import refresh
from src.dashboard.model import prepare_baseline


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--as-of", type=date.fromisoformat)
    parser.add_argument("--run-id")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--kind", choices=["provisional", "weekly"], default="provisional")
    args = parser.parse_args()
    config = load_config()
    if args.prepare_only:
        prepare_baseline(config)
        print("Baseline verified")
        return 0
    if not args.as_of:
        parser.error("--as-of is required for a refresh")
    return refresh(config, args.as_of, run_id=args.run_id, full=args.full, kind=args.kind)


if __name__ == "__main__":
    raise SystemExit(main())
