"""Refresh NQ fundamentals when the governed current universe is available."""

import argparse
from datetime import date
import os
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.fundamentals import build_current_fundamental_snapshot
from src.nq.part2_audit import build_sec_coverage, collect_sec_fundamentals, load_part2_config
from src.nq.providers.base import HttpClient, ProviderError, atomic_csv, load_provider_environment, utc_now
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
        print("BLOCKED: governed current universe is unavailable; no SEC requests made.")
        return 2
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent:
        print("BLOCKED: SEC_USER_AGENT is unavailable; no SEC requests made.")
        return 2
    try:
        mappings, fundamentals = collect_sec_fundamentals(
            universe,
            config=config,
            user_agent=user_agent,
            client=HttpClient(attempts=int(config["sec"]["attempts"]), timeout=float(config["sec"]["timeout_seconds"])),
            as_of=args.as_of,
            retrieved_at=utc_now(),
            cache_root=ROOT / config["sec"]["cache_root"],
        )
    except ProviderError as exc:
        print(f"FAILED: SEC collection stopped safely ({type(exc).__name__}).")
        return 2
    snapshot = build_current_fundamental_snapshot(fundamentals, universe)
    coverage = build_sec_coverage(universe, mappings, fundamentals)
    atomic_csv(fundamentals, output)
    atomic_csv(mappings, ROOT / config["outputs"]["fundamental_root"] / "sec_ticker_cik_mapping.csv")
    atomic_csv(snapshot, ROOT / config["outputs"]["fundamental_root"] / "current_fundamental_features.csv")
    atomic_csv(snapshot, ROOT / config["outputs"]["result_root"] / "current_fundamental_snapshot.csv")
    atomic_csv(coverage, ROOT / config["outputs"]["result_root"] / "fundamental_coverage.csv")
    print(
        f"SEC collection complete: universe={len(universe)}; "
        f"mapped={coverage['mapping_status'].eq('MAPPED').sum()}; "
        f"companies={coverage['coverage_status'].eq('AVAILABLE').sum()}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
