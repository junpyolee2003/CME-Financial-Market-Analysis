"""Validate manual ISM inputs and publish only current values to operations."""

from __future__ import annotations

import argparse
from datetime import date, datetime
from pathlib import Path
import sys
from zoneinfo import ZoneInfo


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.operations.manual_inputs import load_specs, refresh_manual_inputs  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check ISM PMI manual files and stage current regime inputs."
    )
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=None,
        help="End-of-day cutoff in YYYY-MM-DD; defaults to New York date.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=PROJECT_ROOT / "config" / "manual_inputs_v1.yaml",
    )
    parser.add_argument("--output-dir", type=Path, default=None)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    specs, config = load_specs(args.config)
    as_of = args.as_of or datetime.now(ZoneInfo("America/New_York")).date()
    output_dir = args.output_dir or PROJECT_ROOT / str(config["output_dir"])
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir

    status, eligible = refresh_manual_inputs(
        specs,
        output_dir=output_dir,
        as_of=as_of,
    )
    display = [
        "series_id",
        "expected_reference_month",
        "latest_reference_month",
        "latest_value",
        "status",
        "action",
        "eligible_for_regime",
        "message",
    ]
    print(status[display].to_string(index=False))
    print("\nRegime-eligible latest values")
    print(eligible.to_string(index=False) if not eligible.empty else "(none)")

    unhealthy = status.loc[status["status"] != "ok"]
    return 1 if not unhealthy.empty else 0


if __name__ == "__main__":
    raise SystemExit(main())
