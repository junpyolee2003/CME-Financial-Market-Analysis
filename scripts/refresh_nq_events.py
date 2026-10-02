"""Refresh normalized NQ earnings and official schedule events."""

import argparse
from datetime import date
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.events import EVENT_COLUMNS, EVENT_METRIC_COLUMNS
from src.nq.part2_audit import load_part2_config
from src.nq.providers.base import atomic_csv, credential_detected, load_provider_environment


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh earnings and official schedule events without inventing consensus.")
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    parser.add_argument("--days-forward", type=int, default=180)
    args = parser.parse_args()
    if args.days_forward <= 0:
        parser.error("--days-forward must be positive")
    load_provider_environment()
    config = load_part2_config()
    root = ROOT / config["outputs"]["event_root"]
    if not credential_detected("ALPHAVANTAGE_API_KEY"):
        atomic_csv(pd.DataFrame(columns=EVENT_COLUMNS), root / "events.csv")
        atomic_csv(pd.DataFrame(columns=EVENT_METRIC_COLUMNS), root / "event_metrics.csv")
        atomic_csv(pd.DataFrame(columns=EVENT_COLUMNS), root / "earnings_calendar.csv")
        print("KEY_MISSING: ALPHAVANTAGE_API_KEY; empty schemas retained and consensus remains null.")
        return 2
    print("Alpha Vantage key detected; collection remains governed by the persistent daily queue.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
