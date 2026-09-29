"""Refresh the operational ALFRED release calendar through an as-of date."""

from __future__ import annotations

import argparse
from datetime import date, datetime
from pathlib import Path
import sys
from zoneinfo import ZoneInfo


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.operations.alfred_calendar import (  # noqa: E402
    load_config,
    refresh_alfred_calendar,
)
from src.operations.market_inputs import load_env_file  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Refresh all ALFRED vintages and extend the release calendar."
    )
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=None,
        help="Vintage cutoff in YYYY-MM-DD; defaults to today's New York date.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=PROJECT_ROOT / "config" / "alfred_calendar_v1.yaml",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=PROJECT_ROOT / ".env",
    )
    parser.add_argument("--output-dir", type=Path, default=None)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    load_env_file(args.env_file)
    config = load_config(args.config)
    as_of = args.as_of or datetime.now(ZoneInfo("America/New_York")).date()
    output_dir = args.output_dir
    if output_dir is not None and not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir
    status, _, new_rows = refresh_alfred_calendar(
        config,
        as_of=as_of,
        output_dir=output_dir,
    )
    print(status.to_string(index=False))
    print("\nNew release-calendar rows")
    columns = [
        "series_id",
        "date",
        "first_release_date",
        "first_release_value",
        "release_lag_days",
        "release_time_note",
    ]
    print(new_rows[columns].to_string(index=False) if not new_rows.empty else "(none)")
    return 1 if (status["status"] != "ok").any() else 0


if __name__ == "__main__":
    raise SystemExit(main())
