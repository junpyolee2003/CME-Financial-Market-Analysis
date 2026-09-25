from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT / "data"

CACHE_DIR = (
    DATA_DIR
    / "update_cache"
    / "macro_native"
)

OUTPUT_PATH = (
    DATA_DIR
    / "raw"
    / "frozen_baseline"
    / "macro_target_series_2026-09-23.csv"
)

BASELINE_RELEASE_AWARE_PATH = (
    DATA_DIR
    / "master"
    / "regime_native_31_release_aware.parquet"
)

SNAPSHOT_DATE = pd.Timestamp("2026-09-23")


CONFIG = {
    "CPI": {
        "frequency": "M",
        "series": {
            "Headline_CPI_YoY":
                "CPI_Headline_YoY",
            "Core_CPI_YoY":
                "CPI_Core_YoY",
        },
    },

    "PPI": {
        "frequency": "M",
        "series": {
            "Headline_PPI_YoY":
                "PPI_Headline_YoY",
            "Core_PPI_YoY":
                "PPI_Core_YoY",
        },
    },

    "PCE": {
        "frequency": "M",
        "series": {
            "Headline_PCE_YoY":
                "PCE_Headline_YoY",
            "Core_PCE_YoY":
                "PCE_Core_YoY",
        },
    },

    "GDP": {
        "frequency": "Q",
        "series": {
            "Nominal_GDP_YoY":
                "GDP_Nominal_YoY",
            "Real_GDP_YoY":
                "GDP_Real_YoY",
        },
    },

    "Initial_Claims": {
        "frequency": "W",
        "series": {
            "Initial_Claims_4W_MA":
                "Initial_Claims_4W_MA",
        },
    },

    "Unemployment_Rate": {
        "frequency": "M",
        "series": {
            "Unemployment_Rate_SA_Pct":
                "Unemployment_Rate",
        },
    },
}


EXPECTED_LATEST = {
    "CPI_Headline_YoY":
        ("2026-08-01", 0.033965),

    "CPI_Core_YoY":
        ("2026-08-01", 0.024460),

    "PPI_Headline_YoY":
        ("2026-08-01", 0.054447),

    "PPI_Core_YoY":
        ("2026-08-01", 0.046223),

    "PCE_Headline_YoY":
        ("2026-07-01", 0.037012),

    "PCE_Core_YoY":
        ("2026-07-01", 0.033441),

    "GDP_Nominal_YoY":
        ("2026-06-30", 0.065616),

    "GDP_Real_YoY":
        ("2026-06-30", 0.020977),

    "Initial_Claims_4W_MA":
        ("2026-09-12", 203250.0),

    "Unemployment_Rate":
        ("2026-08-01", 4.1),
}


def export_cache_targets() -> pd.DataFrame:
    pieces = []

    for dataset, info in CONFIG.items():
        path = (
            CACHE_DIR
            / f"{dataset}.parquet"
        )

        if not path.exists():
            raise FileNotFoundError(
                f"Missing frozen macro cache: {path}"
            )

        df = pd.read_parquet(path)

        if "Date" not in df.columns:
            raise ValueError(
                f"{dataset}: Date column missing."
            )

        df["Date"] = pd.to_datetime(
            df["Date"],
            errors="coerce",
        )

        df = df[
            df["Date"] <= SNAPSHOT_DATE
        ].copy()

        for raw_column, series_name in (
            info["series"].items()
        ):
            if raw_column not in df.columns:
                raise ValueError(
                    f"{dataset}: missing column "
                    f"{raw_column}"
                )

            temp = df[
                [
                    "Date",
                    raw_column,
                ]
            ].copy()

            temp.columns = [
                "Reference_Date",
                "Value",
            ]

            # IMPORTANT:
            # Do not drop NaN values.
            # The frozen update pipeline may have
            # intentionally/accidentally overwritten
            # seed values with NaN at rolling-window
            # boundaries, and those gaps are part of
            # the frozen model state.
            temp["Value"] = pd.to_numeric(
                temp["Value"],
                errors="coerce",
            )

            temp["Series"] = series_name
            temp["Native_Frequency"] = (
                info["frequency"]
            )
            temp["Source"] = (
                "Frozen_Macro_Update_Cache"
            )
            temp["Source_Dataset"] = dataset

            pieces.append(
                temp[
                    [
                        "Series",
                        "Reference_Date",
                        "Value",
                        "Native_Frequency",
                        "Source",
                        "Source_Dataset",
                    ]
                ]
            )

    result = pd.concat(
        pieces,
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


def verify_latest(
    df: pd.DataFrame,
) -> None:
    print()
    print("=" * 90)
    print("LATEST FROZEN MACRO TARGETS")
    print("=" * 90)

    failures = []

    for series_name in sorted(
        EXPECTED_LATEST
    ):
        temp = df[
            (df["Series"] == series_name)
            & df["Value"].notna()
        ].sort_values(
            "Reference_Date"
        )

        if temp.empty:
            failures.append(
                f"{series_name}: no non-null values"
            )
            continue

        row = temp.iloc[-1]

        actual_date = pd.Timestamp(
            row["Reference_Date"]
        ).normalize()

        actual_value = float(
            row["Value"]
        )

        expected_date_text, expected_value = (
            EXPECTED_LATEST[series_name]
        )

        expected_date = pd.Timestamp(
            expected_date_text
        )

        date_ok = (
            actual_date == expected_date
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
            f"{actual_date.date()} "
            f"{actual_value:.9f}"
        )

        if not date_ok:
            failures.append(
                f"{series_name}: date mismatch"
            )

        if not value_ok:
            failures.append(
                f"{series_name}: value mismatch "
                f"expected={expected_value}, "
                f"actual={actual_value}"
            )

    if failures:
        raise RuntimeError(
            "\n".join(failures)
        )


def print_null_summary(
    df: pd.DataFrame,
) -> None:
    summary = (
        df.groupby("Series")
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
    print("FROZEN MACRO CACHE SUMMARY")
    print("=" * 90)

    print(
        summary.to_string()
    )


def compare_to_frozen_master(
    exported: pd.DataFrame,
) -> None:
    if not BASELINE_RELEASE_AWARE_PATH.exists():
        print()
        print(
            "Frozen local release-aware master "
            "not found; exact comparison skipped."
        )
        return

    baseline = pd.read_parquet(
        BASELINE_RELEASE_AWARE_PATH
    )

    required = {
        "Series",
        "Reference_Date",
        "Value",
    }

    missing = required - set(
        baseline.columns
    )

    if missing:
        raise ValueError(
            "Frozen master missing columns: "
            f"{sorted(missing)}"
        )

    names = set(
        exported["Series"].unique()
    )

    baseline = baseline[
        baseline["Series"].isin(names)
    ][
        [
            "Series",
            "Reference_Date",
            "Value",
        ]
    ].copy()

    baseline["Reference_Date"] = (
        pd.to_datetime(
            baseline["Reference_Date"],
            errors="coerce",
        )
    )

    baseline["Value"] = pd.to_numeric(
        baseline["Value"],
        errors="coerce",
    )

    baseline = (
        baseline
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

    left = exported[
        [
            "Series",
            "Reference_Date",
            "Value",
        ]
    ].copy()

    left["Reference_Date"] = pd.to_datetime(
        left["Reference_Date"]
    )

    merged = left.merge(
        baseline,
        on=[
            "Series",
            "Reference_Date",
        ],
        how="outer",
        suffixes=(
            "_export",
            "_baseline",
        ),
        indicator=True,
    )

    print()
    print("=" * 90)
    print("EXACT FROZEN MASTER COMPARISON")
    print("=" * 90)

    non_both = int(
        (merged["_merge"] != "both").sum()
    )

    print(
        "Row-key mismatches:",
        non_both,
    )

    a = pd.to_numeric(
        merged["Value_export"],
        errors="coerce",
    ).to_numpy(dtype=float)

    b = pd.to_numeric(
        merged["Value_baseline"],
        errors="coerce",
    ).to_numpy(dtype=float)

    close = np.isclose(
        a,
        b,
        rtol=1e-12,
        atol=1e-12,
        equal_nan=True,
    )

    value_mismatches = int(
        (~close).sum()
    )

    print(
        "Value mismatches:",
        value_mismatches,
    )

    if (
        non_both != 0
        or value_mismatches != 0
    ):
        bad = merged[
            (merged["_merge"] != "both")
            | (~close)
        ].head(20)

        print()
        print(
            bad.to_string(
                index=False
            )
        )

        raise RuntimeError(
            "Frozen macro cache does not "
            "exactly match frozen master."
        )

    print()
    print(
        "PASS: exported macro target series "
        "exactly match the frozen master."
    )


def main() -> None:
    print("=" * 90)
    print(
        "EXPORT FROZEN MACRO TARGET INPUTS"
    )
    print("=" * 90)

    df = export_cache_targets()

    if df["Series"].nunique() != 10:
        raise RuntimeError(
            "Expected 10 frozen macro "
            "target series."
        )

    print_null_summary(df)

    verify_latest(df)

    compare_to_frozen_master(df)

    OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    df.to_csv(
        OUTPUT_PATH,
        index=False,
        encoding="utf-8-sig",
    )

    print()
    print("Output:")
    print(OUTPUT_PATH)

    print()
    print(
        "PASS: frozen macro target "
        "inputs exported."
    )


if __name__ == "__main__":
    main()