from __future__ import annotations

import math
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]

CACHE_DIR = ROOT / "data" / "update_cache"
MACRO_CACHE_DIR = CACHE_DIR / "macro_native"
MARKET_CACHE_DIR = CACHE_DIR / "market_native"

OUTPUT_DIR = (
    ROOT
    / "data"
    / "raw"
    / "frozen_baseline"
    / "tail_2026-09-23"
)


# ---------------------------------------------------------------------
# Exact latest observations used by the frozen 2026-09-23 notebook.
#
# We deliberately cap each series at its frozen latest date so that
# later local cache updates cannot leak into the frozen baseline.
# ---------------------------------------------------------------------

EXPECTED_LATEST = {
    "Initial_Claims_4W_MA": (
        "2026-09-12",
        203250.0,
    ),

    "US_2Y": (
        "2026-09-21",
        4.76,
    ),
    "US_5Y": (
        "2026-09-21",
        4.83,
    ),
    "US_10Y": (
        "2026-09-21",
        4.96,
    ),
    "US_30Y": (
        "2026-09-21",
        5.29,
    ),
    "US_2Y10Y_Spread": (
        "2026-09-22",
        0.25,
    ),
    "US_10Y_TIPS_Real_Yield": (
        "2026-09-21",
        2.62,
    ),
    "US_5Y5Y_Forward_Inflation": (
        "2026-09-22",
        2.34,
    ),
    "Fed_Funds_Rate": (
        "2026-09-21",
        3.88,
    ),
    "VIX": (
        "2026-09-21",
        14.87,
    ),

    "DXY": (
        "2026-09-23",
        100.717003,
    ),
    "Nasdaq100_Futures": (
        "2026-09-23",
        31030.5,
    ),
    "Gold_Futures": (
        "2026-09-23",
        4375.200195,
    ),
    "Silver_Futures": (
        "2026-09-23",
        66.900002,
    ),
    "Copper_Futures": (
        "2026-09-23",
        6.8215,
    ),
    "Natural_Gas_Futures": (
        "2026-09-23",
        3.17,
    ),
}


# Last observation already available in the versioned historical raw layer.
BASE_END = {
    "Initial_Claims_4W_MA":
        pd.Timestamp("2026-09-05"),

    "US_2Y":
        pd.Timestamp("2026-09-18"),
    "US_5Y":
        pd.Timestamp("2026-09-18"),
    "US_10Y":
        pd.Timestamp("2026-09-18"),
    "US_30Y":
        pd.Timestamp("2026-09-18"),
    "US_2Y10Y_Spread":
        pd.Timestamp("2026-09-21"),
    "US_10Y_TIPS_Real_Yield":
        pd.Timestamp("2026-09-18"),
    "US_5Y5Y_Forward_Inflation":
        pd.Timestamp("2026-09-21"),
    "Fed_Funds_Rate":
        pd.Timestamp("2026-09-18"),
    "VIX":
        pd.Timestamp("2026-09-18"),

    "DXY":
        pd.Timestamp("2026-09-18"),
    "Nasdaq100_Futures":
        pd.Timestamp("2026-09-18"),
    "Gold_Futures":
        pd.Timestamp("2026-09-18"),
    "Silver_Futures":
        pd.Timestamp("2026-09-18"),
    "Copper_Futures":
        pd.Timestamp("2026-09-18"),
    "Natural_Gas_Futures":
        pd.Timestamp("2026-09-18"),
}


FRED_SERIES = {
    "US_2Y",
    "US_5Y",
    "US_10Y",
    "US_30Y",
    "US_2Y10Y_Spread",
    "US_10Y_TIPS_Real_Yield",
    "US_5Y5Y_Forward_Inflation",
    "Fed_Funds_Rate",
    "VIX",
}


YAHOO_SERIES = {
    "DXY",
    "Nasdaq100_Futures",
    "Gold_Futures",
    "Silver_Futures",
    "Copper_Futures",
    "Natural_Gas_Futures",
}


def verify_latest(
    series_name: str,
    date,
    value,
) -> None:
    expected_date_text, expected_value = (
        EXPECTED_LATEST[series_name]
    )

    expected_date = pd.Timestamp(
        expected_date_text
    )

    actual_date = pd.Timestamp(
        date
    ).normalize()

    actual_value = float(value)

    if actual_date != expected_date:
        raise RuntimeError(
            f"{series_name}: latest date mismatch\n"
            f"expected={expected_date.date()}\n"
            f"actual={actual_date.date()}"
        )

    if not math.isclose(
        actual_value,
        expected_value,
        rel_tol=1e-9,
        abs_tol=1e-6,
    ):
        raise RuntimeError(
            f"{series_name}: latest value mismatch\n"
            f"expected={expected_value}\n"
            f"actual={actual_value}"
        )


def export_initial_claims() -> pd.DataFrame:
    path = (
        MACRO_CACHE_DIR
        / "Initial_Claims.parquet"
    )

    if not path.exists():
        raise FileNotFoundError(path)

    df = pd.read_parquet(path)

    required = {
        "Date",
        "Initial_Claims_4W_MA",
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            "Initial Claims cache missing columns: "
            f"{sorted(missing)}"
        )

    df["Date"] = pd.to_datetime(
        df["Date"],
        errors="coerce",
    )

    df["Initial_Claims_4W_MA"] = pd.to_numeric(
        df["Initial_Claims_4W_MA"],
        errors="coerce",
    )

    expected_date = pd.Timestamp(
        EXPECTED_LATEST[
            "Initial_Claims_4W_MA"
        ][0]
    )

    tail = df[
        (df["Date"] > BASE_END[
            "Initial_Claims_4W_MA"
        ])
        & (df["Date"] <= expected_date)
    ].copy()

    tail = (
        tail
        .sort_values("Date")
        .drop_duplicates(
            subset=["Date"],
            keep="last",
        )
        .reset_index(drop=True)
    )

    if tail.empty:
        raise RuntimeError(
            "Initial Claims frozen tail is empty."
        )

    latest = tail.iloc[-1]

    verify_latest(
        "Initial_Claims_4W_MA",
        latest["Date"],
        latest["Initial_Claims_4W_MA"],
    )

    output_path = (
        OUTPUT_DIR
        / "Initial_Claims_tail.csv"
    )

    tail.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig",
    )

    return tail


def export_market_tail(
    cache_name: str,
    series_names: set[str],
    output_name: str,
) -> pd.DataFrame:
    path = (
        MARKET_CACHE_DIR
        / f"{cache_name}.parquet"
    )

    if not path.exists():
        raise FileNotFoundError(path)

    df = pd.read_parquet(path)

    required = {
        "Reference_Date",
        "Series",
        "Value",
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"{cache_name} missing columns: "
            f"{sorted(missing)}"
        )

    df["Reference_Date"] = pd.to_datetime(
        df["Reference_Date"],
        errors="coerce",
    )

    df["Value"] = pd.to_numeric(
        df["Value"],
        errors="coerce",
    )

    pieces = []

    for series_name in sorted(series_names):
        expected_date = pd.Timestamp(
            EXPECTED_LATEST[
                series_name
            ][0]
        )

        subset = df[
            (df["Series"] == series_name)
            & (
                df["Reference_Date"]
                > BASE_END[series_name]
            )
            & (
                df["Reference_Date"]
                <= expected_date
            )
        ].copy()

        subset = (
            subset
            .sort_values("Reference_Date")
            .drop_duplicates(
                subset=[
                    "Series",
                    "Reference_Date",
                ],
                keep="last",
            )
            .reset_index(drop=True)
        )

        if subset.empty:
            raise RuntimeError(
                f"{series_name}: frozen tail is empty."
            )

        latest = subset.iloc[-1]

        verify_latest(
            series_name,
            latest["Reference_Date"],
            latest["Value"],
        )

        pieces.append(subset)

    result = pd.concat(
        pieces,
        ignore_index=True,
    )

    result = result.sort_values(
        [
            "Series",
            "Reference_Date",
        ]
    ).reset_index(drop=True)

    output_path = (
        OUTPUT_DIR
        / output_name
    )

    result.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig",
    )

    return result


def print_latest(
    claims_tail: pd.DataFrame,
    fred_tail: pd.DataFrame,
    yahoo_tail: pd.DataFrame,
) -> None:
    rows = []

    claims_latest = (
        claims_tail
        .sort_values("Date")
        .iloc[-1]
    )

    rows.append({
        "Series":
            "Initial_Claims_4W_MA",
        "Reference_Date":
            claims_latest["Date"],
        "Value":
            claims_latest[
                "Initial_Claims_4W_MA"
            ],
    })

    for frame in [
        fred_tail,
        yahoo_tail,
    ]:
        latest = (
            frame
            .sort_values("Reference_Date")
            .groupby(
                "Series",
                as_index=False,
            )
            .tail(1)
        )

        for _, row in latest.iterrows():
            rows.append({
                "Series":
                    row["Series"],
                "Reference_Date":
                    row["Reference_Date"],
                "Value":
                    row["Value"],
            })

    summary = pd.DataFrame(rows)

    summary = summary.sort_values(
        "Series"
    ).reset_index(drop=True)

    print()
    print("=" * 90)
    print("FROZEN TAIL LATEST OBSERVATIONS")
    print("=" * 90)

    print(
        summary.to_string(
            index=False
        )
    )

    print()
    print(
        f"Verified frozen tail series: "
        f"{len(summary)}/{len(EXPECTED_LATEST)}"
    )

    if len(summary) != len(EXPECTED_LATEST):
        raise RuntimeError(
            "Frozen tail series count mismatch."
        )


def main() -> None:
    print("=" * 90)
    print(
        "EXPORT FROZEN 2026-09-23 TAIL INPUTS"
    )
    print("=" * 90)

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    claims_tail = export_initial_claims()

    fred_tail = export_market_tail(
        cache_name="fred_market",
        series_names=FRED_SERIES,
        output_name="fred_market_tail.csv",
    )

    yahoo_tail = export_market_tail(
        cache_name="yahoo_market",
        series_names=YAHOO_SERIES,
        output_name="yahoo_market_tail.csv",
    )

    print_latest(
        claims_tail,
        fred_tail,
        yahoo_tail,
    )

    print()
    print("Output directory:")
    print(OUTPUT_DIR)

    print()
    print(
        "PASS: frozen 2026-09-23 tail "
        "inputs exported and verified."
    )


if __name__ == "__main__":
    main()