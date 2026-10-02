"""Refresh the official current Nasdaq-100 universe only."""

import argparse
from datetime import date
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.part2_audit import load_part2_config
from src.nq.providers.base import ProviderError, atomic_csv, load_provider_environment
from src.nq.providers.ndx_universe import NasdaqUniverseProvider, empty_universe


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh current-only official NDX membership.")
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    load_provider_environment()
    config = load_part2_config()
    provider = NasdaqUniverseProvider(
        config["universe"]["official_url"],
        fallback_url=config["universe"]["official_html_fallback_url"],
        proxy_url=config["alpha_vantage"]["base_url"],
        alpha_vantage_api_key=os.getenv("ALPHAVANTAGE_API_KEY", ""),
    )
    try:
        frame = provider.fetch(args.as_of)
        status = "PROXY_QQQ_CURRENT" if frame.iloc[0]["source_role"] == "PROXY_QQQ_HOLDINGS" else "OK"
    except ProviderError as exc:
        frame, status = empty_universe(), f"FAILED: {type(exc).__name__}"
    output = ROOT / config["outputs"]["result_root"] / "current_ndx_universe.csv"
    atomic_csv(frame, output)
    atomic_csv(provider.proxy_exclusions, ROOT / config["outputs"]["result_root"] / "qqq_proxy_exclusions.csv")
    print(f"Status: {status}; constituents: {len(frame)}")
    print("Historical membership status: DEFERRED_SURVIVORSHIP_RISK")
    return 0 if status == "OK" else 2


if __name__ == "__main__":
    raise SystemExit(main())
