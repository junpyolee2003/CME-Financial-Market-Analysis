"""Refresh operational inputs and calculate a regime for one explicit as-of date."""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.operations.alfred_calendar import load_config as load_alfred_config  # noqa: E402
from src.operations.alfred_calendar import refresh_alfred_calendar  # noqa: E402
from src.operations.manual_inputs import load_specs as load_manual_specs  # noqa: E402
from src.operations.manual_inputs import refresh_manual_inputs  # noqa: E402
from src.operations.market_inputs import load_env_file, load_specs as load_market_specs  # noqa: E402
from src.operations.market_inputs import refresh_market_inputs  # noqa: E402
from src.operations.regime_pipeline import load_config, run_regime  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Refresh approved inputs and run the frozen v2 regime model as of a date."
    )
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    parser.add_argument(
        "--config",
        type=Path,
        default=PROJECT_ROOT / "config" / "regime_operations_v1.yaml",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        action="append",
        default=None,
        help="KEY=VALUE file; repeat for split secret stores. Defaults to repository .env.",
    )
    parser.add_argument("--skip-refresh", action="store_true")
    parser.add_argument("--full", action="store_true")
    return parser.parse_args()


def refresh_inputs(config, as_of: date, *, full: bool) -> None:
    market_specs, market_raw = load_market_specs(config.paths["market_config"])
    market_status, _ = refresh_market_inputs(
        market_specs,
        output_dir=config.paths["market_output"],
        as_of=as_of,
        overlap_days=int(market_raw.get("incremental_overlap_days", 10)),
        full=full,
    )
    manual_specs, _ = load_manual_specs(config.paths["manual_config"])
    manual_status, _ = refresh_manual_inputs(
        manual_specs, output_dir=config.paths["manual_output"], as_of=as_of
    )
    alfred_config = load_alfred_config(config.paths["alfred_config"])
    alfred_status, _, _ = refresh_alfred_calendar(
        alfred_config, as_of=as_of, output_dir=config.paths["alfred_output"]
    )
    unhealthy = []
    for name, frame in (
        ("market", market_status),
        ("manual", manual_status),
        ("alfred", alfred_status),
    ):
        bad = frame.loc[frame["status"] != "ok", "series_id"].astype(str).tolist()
        if bad:
            unhealthy.append(f"{name}={bad}")
    if unhealthy:
        raise RuntimeError("input refresh failed: " + "; ".join(unhealthy))


def main() -> int:
    args = parse_args()
    env_files = args.env_file or [PROJECT_ROOT / ".env"]
    for env_file in env_files:
        load_env_file(env_file)
    config = load_config(args.config)
    try:
        if not args.skip_refresh:
            refresh_inputs(config, args.as_of, full=args.full)
        regime, manifest = run_regime(config, as_of=args.as_of)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    columns = [
        "KMeans_Macro_Regime",
        "Economic_Engine_Regime",
        "Risk_Overlay",
        "Final_Regime",
        "Final_Confidence",
        "Data_Status",
    ]
    print(regime.tail(1)[columns].to_string())
    print(f"\nrequested as-of: {manifest['requested_as_of']}")
    print(f"effective snapshot: {manifest['effective_snapshot_date']}")
    print(f"calibration rows: {manifest['calibration_rows']}")
    print(f"output: {config.paths['output_root'] / args.as_of.isoformat()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
