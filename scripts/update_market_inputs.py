"""CLI for the daily operational market-input refresh."""

from __future__ import annotations

import argparse
from datetime import date, datetime
from pathlib import Path
import sys
from zoneinfo import ZoneInfo


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.operations.market_inputs import (  # noqa: E402
    load_env_file,
    load_specs,
    refresh_market_inputs,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Refresh DGS20, ZW, SKEW, and MOVE operational inputs."
    )
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=None,
        help="Data cutoff in YYYY-MM-DD; defaults to today's New York date.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=PROJECT_ROOT / "config" / "market_inputs_v1.yaml",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Override config output_dir.",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=PROJECT_ROOT / ".env",
        help="Optional KEY=VALUE file. Existing environment variables win.",
    )
    parser.add_argument("--full", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    load_env_file(args.env_file)
    specs, config = load_specs(args.config)
    as_of = args.as_of or datetime.now(ZoneInfo("America/New_York")).date()
    output_dir = args.output_dir or PROJECT_ROOT / str(config["output_dir"])
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir

    status, latest = refresh_market_inputs(
        specs,
        output_dir=output_dir,
        as_of=as_of,
        overlap_days=int(config.get("incremental_overlap_days", 10)),
        full=args.full,
    )
    print(status.to_string(index=False))
    print("\nLatest observations")
    print(latest.to_string(index=False))

    unhealthy = status.loc[status["status"] != "ok"]
    if not unhealthy.empty:
        print("\nUnhealthy market inputs", file=sys.stderr)
        print(
            unhealthy[["series_id", "status", "message"]].to_string(index=False),
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
