from __future__ import annotations

from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT / "data"

BASE_INPUT_PATH = (
    DATA_DIR
    / "processed"
    / "offline_regime_inputs"
    / "reference_series_long.csv"
)

FROZEN_MACRO_PATH = (
    DATA_DIR
    / "raw"
    / "frozen_baseline"
    / "macro_target_series_2026-09-23.csv"
)

OUTPUT_PATH = BASE_INPUT_PATH

SNAPSHOT_DATE = pd.Timestamp("2026-09-23")


FROZEN_MACRO_SERIES = {
    "CPI_Headline_YoY",
    "CPI_Core_YoY",

    "PPI_Headline_YoY",
    "PPI_Core_YoY",

    "PCE_Headline_YoY",
    "PCE_Core_YoY",

    "GDP_Nominal_YoY",
    "GDP_Real_YoY",

    "Initial_Claims_4W_MA",
    "Unemployment_Rate",
}


EXPECTED_31 = {
    "CPI_Headline_YoY",
    "CPI_Core_YoY",
    "PPI_Headline_YoY",
    "PPI_Core_YoY",
    "PCE_Headline_YoY",
    "PCE_Core_YoY",

    "GDP_Nominal_YoY",
    "GDP_Real_YoY",
    "ISM_Manufacturing_PMI",
    "ISM_Services_PMI",
    "Initial_Claims_4W_MA",
    "Unemployment_Rate",

    "US_2Y",
    "US_5Y",
    "US_10Y",
    "US_20Y",
    "US_30Y",
    "US_2Y10Y_Spread",
    "US_10Y_TIPS_Real_Yield",
    "US_5Y5Y_Forward_Inflation",
    "Fed_Funds_Rate",

    "VIX",
    "MOVE",
    "SKEW",
    "DXY",

    "Nasdaq100_Futures",
    "Gold_Futures",
    "Silver_Futures",
    "Copper_Futures",
    "Natural_Gas_Futures",
    "Wheat_Futures",
}


def load_base() -> pd.DataFrame:
    if not BASE_INPUT_PATH.exists():
        raise FileNotFoundError(
            f"Base offline inputs not found:\n"
            f"{BASE_INPUT_PATH}\n\n"
            "Run scripts/build_offline_regime_inputs.py first."
        )

    df = pd.read_csv(
        BASE_INPUT_PATH,
        encoding="utf-8-sig",
    )

    required = {
        "Series",
        "Reference_Date",
        "Value",
        "Native_Frequency",
        "Source",
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"Base input missing columns: "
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

    return df


def load_frozen_macro() -> pd.DataFrame:
    if not FROZEN_MACRO_PATH.exists():
        raise FileNotFoundError(
            f"Frozen macro target snapshot not found:\n"
            f"{FROZEN_MACRO_PATH}"
        )

    df = pd.read_csv(
        FROZEN_MACRO_PATH,
        encoding="utf-8-sig",
    )

    required = {
        "Series",
        "Reference_Date",
        "Value",
        "Native_Frequency",
        "Source",
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"Frozen macro snapshot missing columns: "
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

    df = df[
        df["Reference_Date"] <= SNAPSHOT_DATE
    ].copy()

    actual = set(
        df["Series"]
        .dropna()
        .unique()
    )

    if actual != FROZEN_MACRO_SERIES:
        raise RuntimeError(
            "Frozen macro series set mismatch.\n"
            f"Missing: "
            f"{sorted(FROZEN_MACRO_SERIES - actual)}\n"
            f"Unexpected: "
            f"{sorted(actual - FROZEN_MACRO_SERIES)}"
        )

    # IMPORTANT:
    # Do not drop rows whose Value is NaN.
    #
    # Those NaN observations existed in the frozen
    # macro update cache and determine which releases
    # are absent from the point-in-time as-of view.
    df = (
        df
        .dropna(
            subset=[
                "Series",
                "Reference_Date",
            ]
        )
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

    return df[
        [
            "Series",
            "Reference_Date",
            "Value",
            "Native_Frequency",
            "Source",
        ]
    ]


def print_macro_summary(
    df: pd.DataFrame,
) -> None:
    macro = df[
        df["Series"].isin(
            FROZEN_MACRO_SERIES
        )
    ].copy()

    summary = (
        macro
        .groupby("Series")
        .agg(
            rows=("Value", "size"),
            non_null=("Value", "count"),
            start=("Reference_Date", "min"),
            end=("Reference_Date", "max"),
        )
    )

    summary["null_rows"] = (
        summary["rows"]
        - summary["non_null"]
    )

    print()
    print("=" * 90)
    print("FROZEN MACRO TARGET SUMMARY")
    print("=" * 90)

    print(
        summary.to_string()
    )


def main() -> None:
    print("=" * 90)
    print("APPLY FROZEN MACRO TARGET INPUTS")
    print("=" * 90)

    base = load_base()

    frozen_macro = (
        load_frozen_macro()
    )

    print()
    print(
        "Base rows:",
        len(base),
    )

    print(
        "Frozen macro rows:",
        len(frozen_macro),
    )

    # Remove reconstructed versions of the ten
    # macro target series completely.
    base_without_macro = base[
        ~base["Series"].isin(
            FROZEN_MACRO_SERIES
        )
    ].copy()

    # Replace them with the exact frozen cache state.
    result = pd.concat(
        [
            base_without_macro,
            frozen_macro,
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

    actual_series = set(
        result["Series"]
        .dropna()
        .unique()
    )

    missing = (
        EXPECTED_31
        - actual_series
    )

    unexpected = (
        actual_series
        - EXPECTED_31
    )

    duplicates = int(
        result.duplicated(
            subset=[
                "Series",
                "Reference_Date",
            ]
        ).sum()
    )

    print()
    print(
        "Unique regime series:",
        f"{len(actual_series)}/31",
    )

    print(
        "Duplicate observations:",
        duplicates,
    )

    if missing:
        print(
            "Missing series:",
            sorted(missing),
        )

    if unexpected:
        print(
            "Unexpected series:",
            sorted(unexpected),
        )

    if (
        len(actual_series) != 31
        or missing
        or unexpected
        or duplicates != 0
    ):
        raise RuntimeError(
            "Frozen macro overlay QA failed."
        )

    print_macro_summary(
        result
    )

    OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    result.to_csv(
        OUTPUT_PATH,
        index=False,
        encoding="utf-8-sig",
    )

    print()
    print("Output:")
    print(OUTPUT_PATH)

    print()
    print(
        "PASS: 10 reconstructed macro series "
        "replaced with exact frozen macro cache state."
    )


if __name__ == "__main__":
    main()