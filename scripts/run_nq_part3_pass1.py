"""Run NQ Part 3 Pass 1 governed market-driver infrastructure."""

import argparse
from datetime import date
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.market_drivers import DEFAULT_CONFIG, run_part3_pass1


def main() -> int:
    parser = argparse.ArgumentParser(description="Build NQ Part 3 Pass 1 governed input catalogs and snapshots.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--as-of", type=date.fromisoformat)
    args = parser.parse_args()
    result = run_part3_pass1(config_path=args.config, as_of=args.as_of)
    handoff = result["handoff"]
    print(f"Status: {handoff['status']}")
    print(f"Historical features: {len(handoff['usable_historical_features'])}")
    print(f"Cross-asset ready: {handoff['cross_asset_research_ready']}")
    print(f"Ready for Part 3 Pass 2: {handoff['ready_for_part3_pass2']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
