"""Build frozen-regime forward return and roll-sensitivity outputs."""

from __future__ import annotations

from pathlib import Path
import sys

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.analysis.conditional_returns import (
    compute_forward_observations,
    expand_regime_runs,
    summarize_distributions,
    summarize_roll_sensitivity,
)


YFINANCE_DIR = PROJECT_ROOT / "data" / "raw" / "yfinance"
SNAPSHOT_DIR = PROJECT_ROOT / "analysis" / "snapshots"
RESULT_DIR = PROJECT_ROOT / "analysis" / "results"

ASSETS = {
    "NQ": ("NQ=F", "NQ_F_continuous_aux.csv"),
    "CL": ("CL=F", "CL_F_continuous_aux.csv"),
    "NG": ("NG=F", "NG_F_continuous_aux.csv"),
}
HORIZONS = (3, 5, 10)


def suspect_dates(frame: pd.DataFrame, ticker: str) -> set[pd.Timestamp]:
    selected = frame.loc[frame["ticker"] == ticker, "date"]
    return set(pd.to_datetime(selected, errors="coerce").dropna())


def main() -> None:
    RESULT_DIR.mkdir(parents=True, exist_ok=True)

    runs = pd.read_csv(SNAPSHOT_DIR / "frozen_regime_runs_2009_2025.csv")
    nq_prices = pd.read_csv(YFINANCE_DIR / ASSETS["NQ"][1])
    regimes = expand_regime_runs(runs, nq_prices["date"])
    regimes.to_csv(
        SNAPSHOT_DIR / "frozen_monthly_regimes_2009_2025.csv",
        index=False,
        encoding="utf-8-sig",
    )

    meta_dir = YFINANCE_DIR / "_meta"
    return_flags = pd.read_csv(meta_dir / "roll_suspects_return.csv")
    volume_flags = pd.read_csv(meta_dir / "roll_suspects_volume.csv")

    outputs = []
    for asset, (ticker, filename) in ASSETS.items():
        prices = pd.read_csv(YFINANCE_DIR / filename)
        outputs.append(
            compute_forward_observations(
                regimes,
                prices,
                asset=asset,
                ticker=ticker,
                horizons=HORIZONS,
                return_suspect_dates=suspect_dates(return_flags, ticker),
                volume_suspect_dates=suspect_dates(volume_flags, ticker),
            )
        )

    observations = pd.concat(outputs, ignore_index=True)
    summary = summarize_distributions(observations)
    sensitivity = summarize_roll_sensitivity(observations)

    observations.to_csv(
        RESULT_DIR / "forward_return_observations.csv",
        index=False,
        encoding="utf-8-sig",
    )
    summary.to_csv(
        RESULT_DIR / "conditional_forward_returns_summary.csv",
        index=False,
        encoding="utf-8-sig",
    )
    sensitivity.to_csv(
        RESULT_DIR / "roll_sensitivity_summary.csv",
        index=False,
        encoding="utf-8-sig",
    )

    print("monthly regimes:", len(regimes))
    print("regime counts:", regimes["regime"].value_counts().to_dict())
    print("forward observations:", len(observations))
    print("invalid nonpositive-price returns:", int(observations["nonpositive_price"].sum()))
    print(
        "roll-window flags:",
        observations.groupby("asset")[[
            "return_roll_suspect", "volume_roll_suspect"
        ]].sum().astype(int).to_dict("index"),
    )
    print("summary rows:", len(summary))
    print("sensitivity rows:", len(sensitivity))


if __name__ == "__main__":
    main()
