from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]

FROZEN_DIR = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "frozen_baseline"
)

INVENTORY_PATH = (
    PROJECT_ROOT
    / "data"
    / "catalog"
    / "inventory.csv"
)

MANIFEST_PATH = (
    FROZEN_DIR
    / "manifest.csv"
)

BASELINE_ID = "macro_regime_v2_2026-09-23"


INPUTS = [
    {
        "source": "fred",
        "series_id": "DGS20",
        "name": (
            "Market Yield on U.S. Treasury Securities at "
            "20-Year Constant Maturity"
        ),
        "block": "treasury_curve",
        "frequency": "D",
        "units": "Percent",
        "file": "DGS20.csv",
        "note": (
            "Frozen snapshot exported from "
            "data/update_cache/market_native/fred_market.parquet"
        ),
    },
    {
        "source": "yfinance",
        "series_id": "ZW=F",
        "name": "CBOT Wheat Futures continuous close snapshot",
        "block": "market_aux",
        "frequency": "D",
        "units": "price",
        "file": "ZW_F_close.csv",
        "note": (
            "Frozen close series exported from "
            "data/update_cache/market_native/yahoo_market.parquet"
        ),
    },
    {
        "source": "web",
        "series_id": "SKEW",
        "name": "CBOE SKEW Index",
        "block": "financial_conditions",
        "frequency": "D",
        "units": "Index",
        "file": "SKEW.csv",
        "note": (
            "Frozen snapshot exported from "
            "data/update_cache/market_native/skew.parquet; "
            "original source CBOE SKEW_History.csv"
        ),
    },
    {
        "source": "web",
        "series_id": "MOVE",
        "name": "ICE MOVE Index via TradingView TVC:MOVE",
        "block": "financial_conditions",
        "frequency": "D",
        "units": "Index",
        "file": "MOVE.csv",
        "note": (
            "Frozen snapshot exported from "
            "data/update_cache/market_native/move.parquet; "
            "original source TradingView TVC:MOVE"
        ),
    },
]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as handle:
        for chunk in iter(
            lambda: handle.read(1024 * 1024),
            b"",
        ):
            digest.update(chunk)

    return digest.hexdigest()


def validate_snapshot(
    path: Path,
) -> tuple[pd.DataFrame, str]:

    if not path.exists():
        raise FileNotFoundError(
            f"Missing frozen input: {path}"
        )

    df = pd.read_csv(path)

    expected_columns = ["date", "value"]

    if df.columns.tolist() != expected_columns:
        raise ValueError(
            f"{path.name}: expected columns "
            f"{expected_columns}, got {df.columns.tolist()}"
        )

    df["date"] = pd.to_datetime(
        df["date"],
        errors="coerce",
    )

    df["value"] = pd.to_numeric(
        df["value"],
        errors="coerce",
    )

    if df["date"].isna().any():
        raise ValueError(
            f"{path.name}: invalid dates found"
        )

    if df["value"].isna().any():
        raise ValueError(
            f"{path.name}: missing values found"
        )

    if df["date"].duplicated().any():
        raise ValueError(
            f"{path.name}: duplicate dates found"
        )

    if not df["date"].is_monotonic_increasing:
        raise ValueError(
            f"{path.name}: dates are not sorted"
        )

    return df, sha256_file(path)


def main() -> None:

    if not INVENTORY_PATH.exists():
        raise FileNotFoundError(
            f"Missing inventory: {INVENTORY_PATH}"
        )

    inventory = pd.read_csv(
        INVENTORY_PATH,
        encoding="utf-8-sig",
    )

    manifest_rows = []
    inventory_rows = []

    print("=" * 80)
    print("REGISTER FROZEN BASELINE INPUTS")
    print("=" * 80)

    for spec in INPUTS:

        path = FROZEN_DIR / spec["file"]

        df, digest = validate_snapshot(path)

        start_date = (
            df["date"]
            .min()
            .strftime("%Y-%m-%d")
        )

        end_date = (
            df["date"]
            .max()
            .strftime("%Y-%m-%d")
        )

        n_obs = len(df)

        repo_path = (
            f"data\\raw\\frozen_baseline\\"
            f"{spec['file']}"
        )

        note = (
            f"{spec['note']} | "
            f"baseline={BASELINE_ID} | "
            f"sha256={digest}"
        )

        inventory_rows.append(
            {
                "source": spec["source"],
                "series_id": spec["series_id"],
                "name": spec["name"],
                "block": spec["block"],
                "frequency": spec["frequency"],
                "units": spec["units"],
                "start_date": start_date,
                "end_date": end_date,
                "n_obs": n_obs,
                "n_missing": 0,
                "last_updated_at_source": "",
                "collected_at": "2026-09-23",
                "status": "ok",
                "file_path": repo_path,
                "notes": note,
            }
        )

        manifest_rows.append(
            {
                "baseline_id": BASELINE_ID,
                "series_id": spec["series_id"],
                "file_path": repo_path,
                "sha256": digest,
                "n_obs": n_obs,
                "start_date": start_date,
                "end_date": end_date,
            }
        )

        print(
            f"PASS  {spec['series_id']:<8} "
            f"rows={n_obs:<6} "
            f"{start_date} -> {end_date}"
        )

    new_rows = pd.DataFrame(inventory_rows)

    frozen_paths = set(
        new_rows["file_path"]
    )

    inventory = inventory[
        ~inventory["file_path"].isin(
            frozen_paths
        )
    ].copy()

    inventory = pd.concat(
        [
            inventory,
            new_rows,
        ],
        ignore_index=True,
    )

    inventory.to_csv(
        INVENTORY_PATH,
        index=False,
        encoding="utf-8-sig",
    )

    manifest = pd.DataFrame(
        manifest_rows
    )

    manifest.to_csv(
        MANIFEST_PATH,
        index=False,
        encoding="utf-8-sig",
    )

    print()
    print(
        "PASS  inventory updated:"
        f" {INVENTORY_PATH.relative_to(PROJECT_ROOT)}"
    )
    print(
        "PASS  manifest created:"
        f" {MANIFEST_PATH.relative_to(PROJECT_ROOT)}"
    )


if __name__ == "__main__":
    main()