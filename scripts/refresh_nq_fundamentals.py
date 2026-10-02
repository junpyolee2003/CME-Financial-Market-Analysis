"""Refresh NQ fundamentals when the governed current universe is available."""

import argparse
from datetime import date
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.part2_audit import load_part2_config
from src.nq.providers.base import atomic_csv, load_provider_environment
from src.nq.providers.sec_edgar import FUNDAMENTAL_COLUMNS


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh SEC fundamentals for the current governed NDX universe.")
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    load_provider_environment()
    config = load_part2_config()
    universe_path = ROOT / config["outputs"]["result_root"] / "current_ndx_universe.csv"
    universe = pd.read_csv(universe_path) if universe_path.exists() else pd.DataFrame()
    output = ROOT / config["outputs"]["fundamental_root"] / "sec_fundamentals_long.csv"
    if universe.empty:
        atomic_csv(pd.DataFrame(columns=FUNDAMENTAL_COLUMNS), output)
        print("BLOCKED: current official NDX universe is unavailable; no SEC requests made.")
        return 2
    print(f"DEFERRED: collector queue prepared for {len(universe)} symbols; use Pass 1 orchestration after SEC_USER_AGENT is configured.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
