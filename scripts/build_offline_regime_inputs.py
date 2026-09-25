from __future__ import annotations

import math
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
LEGACY_DIR = DATA_DIR / "processed" / "legacy_seeds"

FROZEN_DIR = (
    RAW_DIR
    / "frozen_baseline"
)

TAIL_DIR = (
    FROZEN_DIR
    / "tail_2026-09-23"
)

OUTPUT_DIR = (
    DATA_DIR
    / "processed"
    / "offline_regime_inputs"
)

SNAPSHOT_DATE = pd.Timestamp("2026-09-23")


# ---------------------------------------------------------------------
# Frozen 31-series specification
# ---------------------------------------------------------------------

EXPECTED_LATEST = {
    "CPI_Core_YoY":
        ("2026-08-01", 0.024460),

    "CPI_Headline_YoY":
        ("2026-08-01", 0.033965),

    "Copper_Futures":
        ("2026-09-23", 6.821500),

    "DXY":
        ("2026-09-23", 100.717003),

    "Fed_Funds_Rate":
        ("2026-09-21", 3.880000),

    "GDP_Nominal_YoY":
        ("2026-06-30", 0.065616),

    "GDP_Real_YoY":
        ("2026-06-30", 0.020977),

    "Gold_Futures":
        ("2026-09-23", 4375.200195),

    "ISM_Manufacturing_PMI":
        ("2026-08-01", 54.600000),

    "ISM_Services_PMI":
        ("2026-08-01", 55.400000),

    "Initial_Claims_4W_MA":
        ("2026-09-12", 203250.000000),

    "MOVE":
        ("2026-09-22", 78.560900),

    "Nasdaq100_Futures":
        ("2026-09-23", 31030.500000),

    "Natural_Gas_Futures":
        ("2026-09-23", 3.170000),

    "PCE_Core_YoY":
        ("2026-07-01", 0.033441),

    "PCE_Headline_YoY":
        ("2026-07-01", 0.037012),

    "PPI_Core_YoY":
        ("2026-08-01", 0.046223),

    "PPI_Headline_YoY":
        ("2026-08-01", 0.054447),

    "SKEW":
        ("2026-09-22", 144.800000),

    "Silver_Futures":
        ("2026-09-23", 66.900002),

    "US_10Y":
        ("2026-09-21", 4.960000),

    "US_10Y_TIPS_Real_Yield":
        ("2026-09-21", 2.620000),

    "US_20Y":
        ("2026-09-21", 5.330000),

    "US_2Y":
        ("2026-09-21", 4.760000),

    "US_2Y10Y_Spread":
        ("2026-09-22", 0.250000),

    "US_30Y":
        ("2026-09-21", 5.290000),

    "US_5Y":
        ("2026-09-21", 4.830000),

    "US_5Y5Y_Forward_Inflation":
        ("2026-09-22", 2.340000),

    "Unemployment_Rate":
        ("2026-08-01", 4.100000),

    "VIX":
        ("2026-09-21", 14.870000),

    "Wheat_Futures":
        ("2026-09-23", 709.250000),
}


EXPECTED_SERIES = set(
    EXPECTED_LATEST.keys()
)


FRED_TAIL_SERIES = {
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


YAHOO_TAIL_SERIES = {
    "DXY",
    "Nasdaq100_Futures",
    "Gold_Futures",
    "Silver_Futures",
    "Copper_Futures",
    "Natural_Gas_Futures",
}


def standardize(
    df: pd.DataFrame,
    series_name: str,
    frequency: str,
    source: str,
) -> pd.DataFrame:
    result = df.copy()

    result["Reference_Date"] = pd.to_datetime(
        result["Reference_Date"],
        errors="coerce",
    )

    result["Value"] = pd.to_numeric(
        result["Value"],
        errors="coerce",
    )

    result = result[
        result["Reference_Date"] <= SNAPSHOT_DATE
    ].copy()

    result = (
        result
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

    result["Series"] = series_name
    result["Native_Frequency"] = frequency
    result["Source"] = source

    return result[
        [
            "Series",
            "Reference_Date",
            "Value",
            "Native_Frequency",
            "Source",
        ]
    ]


# ---------------------------------------------------------------------
# Generated legacy macro inputs
# ---------------------------------------------------------------------

def load_legacy_series(
    filename: str,
    value_column: str,
    series_name: str,
    frequency: str,
) -> pd.DataFrame:
    path = LEGACY_DIR / filename

    if not path.exists():
        raise FileNotFoundError(
            f"Missing generated legacy seed: {path}\n"
            "Run scripts/build_legacy_seeds.py first."
        )

    df = pd.read_csv(path)

    required = {
        "Date",
        value_column,
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"{filename} missing columns: "
            f"{sorted(missing)}"
        )

    result = df[
        [
            "Date",
            value_column,
        ]
    ].copy()

    result.columns = [
        "Reference_Date",
        "Value",
    ]

    return standardize(
        result,
        series_name,
        frequency,
        "Rebuilt_Legacy_Seed",
    )


# ---------------------------------------------------------------------
# Historical raw value CSV
# ---------------------------------------------------------------------

def load_value_csv(
    path: Path,
    series_name: str,
    frequency: str = "D",
    source: str = "Versioned_Raw",
) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(
            f"Missing raw input: {path}"
        )

    df = pd.read_csv(path)

    required = {
        "date",
        "value",
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"{path.name} missing columns: "
            f"{sorted(missing)}"
        )

    result = df[
        [
            "date",
            "value",
        ]
    ].copy()

    result.columns = [
        "Reference_Date",
        "Value",
    ]

    return standardize(
        result,
        series_name,
        frequency,
        source,
    )


# ---------------------------------------------------------------------
# Historical Yahoo raw
# ---------------------------------------------------------------------

def load_yahoo_close(
    filename: str,
    series_name: str,
) -> pd.DataFrame:
    path = (
        RAW_DIR
        / "yfinance"
        / filename
    )

    if not path.exists():
        raise FileNotFoundError(
            f"Missing Yahoo raw input: {path}"
        )

    df = pd.read_csv(path)

    if "date" not in df.columns:
        raise ValueError(
            f"{filename} has no date column."
        )

    close_column = None

    for candidate in (
        "Close",
        "Adj Close",
        "value",
    ):
        if candidate in df.columns:
            close_column = candidate
            break

    if close_column is None:
        raise ValueError(
            f"{filename} has no usable "
            "Close / Adj Close / value column."
        )

    result = df[
        [
            "date",
            close_column,
        ]
    ].copy()

    result.columns = [
        "Reference_Date",
        "Value",
    ]

    return standardize(
        result,
        series_name,
        "D",
        "YahooFinance_Versioned_Raw",
    )


# ---------------------------------------------------------------------
# Frozen tail loaders
# ---------------------------------------------------------------------

def load_fred_tail(
    series_name: str,
) -> pd.DataFrame:
    path = (
        TAIL_DIR
        / "fred_market_tail.csv"
    )

    if not path.exists():
        raise FileNotFoundError(
            f"Missing frozen FRED tail: {path}"
        )

    df = pd.read_csv(path)

    required = {
        "Reference_Date",
        "Series",
        "Value",
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"FRED tail missing columns: "
            f"{sorted(missing)}"
        )

    result = df[
        df["Series"] == series_name
    ][
        [
            "Reference_Date",
            "Value",
        ]
    ].copy()

    if result.empty:
        raise RuntimeError(
            f"No FRED frozen tail for {series_name}"
        )

    return standardize(
        result,
        series_name,
        "D",
        "Frozen_2026_09_23_Tail",
    )


def load_yahoo_tail(
    series_name: str,
) -> pd.DataFrame:
    path = (
        TAIL_DIR
        / "yahoo_market_tail.csv"
    )

    if not path.exists():
        raise FileNotFoundError(
            f"Missing frozen Yahoo tail: {path}"
        )

    df = pd.read_csv(path)

    required = {
        "Reference_Date",
        "Series",
        "Value",
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"Yahoo tail missing columns: "
            f"{sorted(missing)}"
        )

    result = df[
        df["Series"] == series_name
    ][
        [
            "Reference_Date",
            "Value",
        ]
    ].copy()

    if result.empty:
        raise RuntimeError(
            f"No Yahoo frozen tail for {series_name}"
        )

    return standardize(
        result,
        series_name,
        "D",
        "Frozen_2026_09_23_Tail",
    )


def load_claims_tail() -> pd.DataFrame:
    path = (
        TAIL_DIR
        / "Initial_Claims_tail.csv"
    )

    if not path.exists():
        raise FileNotFoundError(
            f"Missing frozen Claims tail: {path}"
        )

    df = pd.read_csv(path)

    required = {
        "Date",
        "Initial_Claims_4W_MA",
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"Claims tail missing columns: "
            f"{sorted(missing)}"
        )

    result = df[
        [
            "Date",
            "Initial_Claims_4W_MA",
        ]
    ].copy()

    result.columns = [
        "Reference_Date",
        "Value",
    ]

    return standardize(
        result,
        "Initial_Claims_4W_MA",
        "W",
        "Frozen_2026_09_23_Tail",
    )


# ---------------------------------------------------------------------
# Merge historical raw + immutable frozen tail
# ---------------------------------------------------------------------

def merge_series(
    base: pd.DataFrame,
    tail: pd.DataFrame,
) -> pd.DataFrame:
    result = pd.concat(
        [
            base,
            tail,
        ],
        ignore_index=True,
    )

    result = (
        result
        .sort_values(
            [
                "Series",
                "Reference_Date",
            ]
        )
        .drop_duplicates(
            subset=[
                "Series",
                "Reference_Date",
            ],
            keep="last",
        )
        .reset_index(drop=True)
    )

    return result


# ---------------------------------------------------------------------
# Frozen snapshot verification
# ---------------------------------------------------------------------

def verify_latest_snapshot(
    result: pd.DataFrame,
) -> None:
    latest = (
        result
        .sort_values("Reference_Date")
        .groupby(
            "Series",
            as_index=False,
        )
        .tail(1)
        .sort_values("Series")
        .reset_index(drop=True)
    )

    errors = []

    print()
    print("=" * 90)
    print("FROZEN 2026-09-23 SNAPSHOT VERIFICATION")
    print("=" * 90)

    for _, row in latest.iterrows():
        series_name = row["Series"]

        if series_name not in EXPECTED_LATEST:
            errors.append(
                f"Unexpected series: {series_name}"
            )
            continue

        expected_date_text, expected_value = (
            EXPECTED_LATEST[series_name]
        )

        expected_date = pd.Timestamp(
            expected_date_text
        )

        actual_date = pd.Timestamp(
            row["Reference_Date"]
        ).normalize()

        actual_value = float(
            row["Value"]
        )

        date_ok = (
            actual_date
            == expected_date
        )

        value_ok = math.isclose(
            actual_value,
            expected_value,
            rel_tol=1e-8,
            abs_tol=5e-6,
        )

        status = (
            "PASS"
            if date_ok and value_ok
            else "FAIL"
        )

        print(
            f"{status:<5} "
            f"{series_name:<28} "
            f"{actual_date.date()}  "
            f"{actual_value:.9f}"
        )

        if not date_ok:
            errors.append(
                f"{series_name}: "
                f"date expected={expected_date.date()} "
                f"actual={actual_date.date()}"
            )

        if not value_ok:
            errors.append(
                f"{series_name}: "
                f"value expected={expected_value} "
                f"actual={actual_value}"
            )

    actual_series = set(
        latest["Series"]
    )

    missing_series = (
        EXPECTED_SERIES
        - actual_series
    )

    for series_name in sorted(
        missing_series
    ):
        errors.append(
            f"Missing latest series: "
            f"{series_name}"
        )

    print()
    print(
        f"Verified snapshot series: "
        f"{len(latest)}/31"
    )

    if errors:
        print()
        print("Snapshot verification errors:")

        for error in errors:
            print(
                f"  - {error}"
            )

        raise RuntimeError(
            "Frozen latest snapshot verification failed."
        )

    print()
    print(
        "PASS: all 31 latest dates and values "
        "match the frozen 2026-09-23 snapshot."
    )


def main() -> None:
    print("=" * 90)
    print("BUILD OFFLINE FROZEN REGIME INPUTS")
    print("=" * 90)

    frames: list[pd.DataFrame] = []

    # -----------------------------------------------------------------
    # Inflation
    # -----------------------------------------------------------------

    frames.append(
        load_legacy_series(
            "CPI_Master_VSCode_Clean.csv",
            "Headline_CPI_YoY",
            "CPI_Headline_YoY",
            "M",
        )
    )

    frames.append(
        load_legacy_series(
            "CPI_Master_VSCode_Clean.csv",
            "Core_CPI_YoY",
            "CPI_Core_YoY",
            "M",
        )
    )

    frames.append(
        load_legacy_series(
            "PPI_Master_VSCode_Clean.csv",
            "Headline_PPI_YoY",
            "PPI_Headline_YoY",
            "M",
        )
    )

    frames.append(
        load_legacy_series(
            "PPI_Master_VSCode_Clean.csv",
            "Core_PPI_YoY",
            "PPI_Core_YoY",
            "M",
        )
    )

    frames.append(
        load_legacy_series(
            "PCE_Master_VSCode_Clean.csv",
            "Headline_PCE_YoY",
            "PCE_Headline_YoY",
            "M",
        )
    )

    frames.append(
        load_legacy_series(
            "PCE_Master_VSCode_Clean.csv",
            "Core_PCE_YoY",
            "PCE_Core_YoY",
            "M",
        )
    )

    # -----------------------------------------------------------------
    # Growth
    # -----------------------------------------------------------------

    frames.append(
        load_legacy_series(
            "GDP_Master_VSCode_Clean.csv",
            "Nominal_GDP_YoY",
            "GDP_Nominal_YoY",
            "Q",
        )
    )

    frames.append(
        load_legacy_series(
            "GDP_Master_VSCode_Clean.csv",
            "Real_GDP_YoY",
            "GDP_Real_YoY",
            "Q",
        )
    )

    frames.append(
        load_legacy_series(
            "PMI_Manufacturing_VSCode_Clean.csv",
            "ISM_Manufacturing_PMI",
            "ISM_Manufacturing_PMI",
            "M",
        )
    )

    frames.append(
        load_legacy_series(
            "PMI_Services_VSCode_Clean.csv",
            "ISM_Services_PMI",
            "ISM_Services_PMI",
            "M",
        )
    )

    # -----------------------------------------------------------------
    # Labor
    # -----------------------------------------------------------------

    claims_base = (
        load_legacy_series(
            "Initial_Claims_VSCode_Clean.csv",
            "Initial_Claims_4W_MA",
            "Initial_Claims_4W_MA",
            "W",
        )
    )

    claims_tail = (
        load_claims_tail()
    )

    frames.append(
        merge_series(
            claims_base,
            claims_tail,
        )
    )

    frames.append(
        load_legacy_series(
            "Unemployment_Rate_VSCode_Clean.csv",
            "Unemployment_Rate_SA_Pct",
            "Unemployment_Rate",
            "M",
        )
    )

    # -----------------------------------------------------------------
    # Historical FRED daily + frozen tails
    # -----------------------------------------------------------------

    fred_daily = {
        "US_2Y": "DGS2",
        "US_5Y": "DGS5",
        "US_10Y": "DGS10",
        "US_30Y": "DGS30",
        "US_2Y10Y_Spread": "T10Y2Y",
        "US_10Y_TIPS_Real_Yield": "DFII10",
        "US_5Y5Y_Forward_Inflation": "T5YIFR",
        "Fed_Funds_Rate": "DFF",
        "VIX": "VIXCLS",
    }

    for series_name, series_id in fred_daily.items():
        base = load_value_csv(
            RAW_DIR
            / "fred"
            / f"{series_id}.csv",
            series_name,
            "D",
            "FRED_Versioned_Raw",
        )

        if series_name in FRED_TAIL_SERIES:
            base = merge_series(
                base,
                load_fred_tail(
                    series_name
                ),
            )

        frames.append(base)

    # -----------------------------------------------------------------
    # Already-frozen daily raw
    # -----------------------------------------------------------------

    frames.append(
        load_value_csv(
            FROZEN_DIR / "DGS20.csv",
            "US_20Y",
            "D",
            "Frozen_Baseline_Raw",
        )
    )

    frames.append(
        load_value_csv(
            FROZEN_DIR / "MOVE.csv",
            "MOVE",
            "D",
            "Frozen_Baseline_Raw",
        )
    )

    frames.append(
        load_value_csv(
            FROZEN_DIR / "SKEW.csv",
            "SKEW",
            "D",
            "Frozen_Baseline_Raw",
        )
    )

    frames.append(
        load_value_csv(
            FROZEN_DIR
            / "ZW_F_close.csv",
            "Wheat_Futures",
            "D",
            "Frozen_Baseline_Raw",
        )
    )

    # -----------------------------------------------------------------
    # Yahoo historical raw + frozen tails
    # -----------------------------------------------------------------

    yahoo_series = {
        "DXY":
            "DX-Y.NYB_continuous_aux.csv",

        "Nasdaq100_Futures":
            "NQ_F_continuous_aux.csv",

        "Gold_Futures":
            "GC_F_continuous_aux.csv",

        "Silver_Futures":
            "SI_F_continuous_aux.csv",

        "Copper_Futures":
            "HG_F_continuous_aux.csv",

        "Natural_Gas_Futures":
            "NG_F_continuous_aux.csv",
    }

    for series_name, filename in (
        yahoo_series.items()
    ):
        base = load_yahoo_close(
            filename,
            series_name,
        )

        if series_name in YAHOO_TAIL_SERIES:
            base = merge_series(
                base,
                load_yahoo_tail(
                    series_name
                ),
            )

        frames.append(base)

    # -----------------------------------------------------------------
    # Combine
    # -----------------------------------------------------------------

    result = pd.concat(
        frames,
        ignore_index=True,
    )

    result = (
        result
        .sort_values(
            [
                "Series",
                "Reference_Date",
            ]
        )
        .drop_duplicates(
            subset=[
                "Series",
                "Reference_Date",
            ],
            keep="last",
        )
        .reset_index(drop=True)
    )

    actual_series = set(
        result["Series"].unique()
    )

    missing_series = sorted(
        EXPECTED_SERIES
        - actual_series
    )

    unexpected_series = sorted(
        actual_series
        - EXPECTED_SERIES
    )

    print()
    print(
        "Unique regime series:",
        f"{len(actual_series)}/31",
    )

    if missing_series:
        print(
            "Missing series:",
            missing_series,
        )

    if unexpected_series:
        print(
            "Unexpected series:",
            unexpected_series,
        )

    if (
        len(actual_series) != 31
        or missing_series
        or unexpected_series
    ):
        raise RuntimeError(
            "Offline regime series verification failed."
        )

    duplicate_count = int(
        result.duplicated(
            subset=[
                "Series",
                "Reference_Date",
            ]
        ).sum()
    )

    print(
        "Duplicate observations:",
        duplicate_count,
    )

    if duplicate_count != 0:
        raise RuntimeError(
            "Duplicate observations detected."
        )

    # -----------------------------------------------------------------
    # Verify exact frozen latest snapshot
    # -----------------------------------------------------------------

    verify_latest_snapshot(
        result
    )

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    output_path = (
        OUTPUT_DIR
        / "reference_series_long.csv"
    )

    result.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig",
    )

    print()
    print("Output:")
    print(output_path)

    print()
    print(
        "PASS: frozen regime input layer "
        "reproduced offline without "
        "FRED_API_KEY or update_cache."
    )


if __name__ == "__main__":
    main()