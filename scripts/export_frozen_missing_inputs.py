from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]

CACHE_DIR = (
    PROJECT_ROOT
    / "data"
    / "update_cache"
    / "market_native"
)

OUTPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "frozen_baseline"
)

OUTPUT_DIR.mkdir(
    parents=True,
    exist_ok=True,
)


def export_series(
    cache_file: str,
    series_name: str,
    output_file: str,
) -> pd.DataFrame:

    cache_path = CACHE_DIR / cache_file

    if not cache_path.exists():
        raise FileNotFoundError(
            f"Missing cache: {cache_path}"
        )

    df = pd.read_parquet(cache_path)

    required = {
        "Reference_Date",
        "Series",
        "Value",
    }

    missing_columns = required - set(df.columns)

    if missing_columns:
        raise ValueError(
            f"{cache_file}: missing columns "
            f"{sorted(missing_columns)}"
        )

    out = (
        df.loc[
            df["Series"].eq(series_name),
            [
                "Reference_Date",
                "Value",
            ],
        ]
        .copy()
    )

    if out.empty:
        raise ValueError(
            f"{series_name}: no observations found "
            f"in {cache_file}"
        )

    out["Reference_Date"] = pd.to_datetime(
        out["Reference_Date"],
        errors="coerce",
    )

    out["Value"] = pd.to_numeric(
        out["Value"],
        errors="coerce",
    )

    out = (
        out
        .dropna(
            subset=[
                "Reference_Date",
                "Value",
            ]
        )
        .sort_values("Reference_Date")
        .drop_duplicates(
            subset=["Reference_Date"],
            keep="last",
        )
        .reset_index(drop=True)
    )

    out = out.rename(
        columns={
            "Reference_Date": "date",
            "Value": "value",
        }
    )

    out["date"] = (
        out["date"]
        .dt.normalize()
        .dt.strftime("%Y-%m-%d")
    )

    output_path = OUTPUT_DIR / output_file

    out.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig",
    )

    print(
        f"PASS  {series_name:<20} "
        f"rows={len(out):>6}  "
        f"{out['date'].iloc[0]} -> "
        f"{out['date'].iloc[-1]}  "
        f"{output_path.relative_to(PROJECT_ROOT)}"
    )

    return out


def main() -> None:

    print("=" * 80)
    print("EXPORT FROZEN BASELINE INPUTS")
    print("=" * 80)

    export_series(
        cache_file="fred_market.parquet",
        series_name="US_20Y",
        output_file="DGS20.csv",
    )

    export_series(
        cache_file="yahoo_market.parquet",
        series_name="Wheat_Futures",
        output_file="ZW_F_close.csv",
    )

    export_series(
        cache_file="skew.parquet",
        series_name="SKEW",
        output_file="SKEW.csv",
    )

    export_series(
        cache_file="move.parquet",
        series_name="MOVE",
        output_file="MOVE.csv",
    )

    print()
    print("Frozen baseline export complete.")


if __name__ == "__main__":
    main()