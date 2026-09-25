from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar
from pandas.tseries.offsets import CustomBusinessDay


ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT / "data"

INPUT_PATH = (
    DATA_DIR
    / "processed"
    / "offline_regime_inputs"
    / "reference_series_long.csv"
)

RELEASE_CALENDAR_PATH = (
    DATA_DIR
    / "raw"
    / "frozen_baseline"
    / "macro_release_calendar_2026-09-23.parquet"
)

OUTPUT_DIR = (
    DATA_DIR
    / "processed"
    / "offline_regime_views"
)

BASELINE_DAILY_PATH = (
    DATA_DIR
    / "processed"
    / "regime_daily.parquet"
)

BASELINE_MONTHLY_PATH = (
    DATA_DIR
    / "processed"
    / "regime_monthly.parquet"
)

SNAPSHOT_DATE = pd.Timestamp("2026-09-23")

US_BUSINESS_DAY = CustomBusinessDay(
    calendar=USFederalHolidayCalendar()
)


# ---------------------------------------------------------------------
# Exact original 31-series order from the frozen notebook
# ---------------------------------------------------------------------

SERIES_ORDER = [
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
]


# ---------------------------------------------------------------------
# Macro series → frozen release-calendar dataset
# ---------------------------------------------------------------------

MACRO_DATASET = {
    "CPI_Headline_YoY": "CPI",
    "CPI_Core_YoY": "CPI",

    "PPI_Headline_YoY": "PPI",
    "PPI_Core_YoY": "PPI",

    "PCE_Headline_YoY": "PCE",
    "PCE_Core_YoY": "PCE",

    "GDP_Nominal_YoY": "GDP",
    "GDP_Real_YoY": "GDP",

    "ISM_Manufacturing_PMI":
        "Manufacturing_PMI",

    "ISM_Services_PMI":
        "Services_PMI",

    "Initial_Claims_4W_MA":
        "Initial_Claims",

    "Unemployment_Rate":
        "Unemployment_Rate",
}


EXPECTED_FREQUENCY = {
    "CPI_Headline_YoY": "M",
    "CPI_Core_YoY": "M",
    "PPI_Headline_YoY": "M",
    "PPI_Core_YoY": "M",
    "PCE_Headline_YoY": "M",
    "PCE_Core_YoY": "M",

    "GDP_Nominal_YoY": "Q",
    "GDP_Real_YoY": "Q",

    "ISM_Manufacturing_PMI": "M",
    "ISM_Services_PMI": "M",

    "Initial_Claims_4W_MA": "W",
    "Unemployment_Rate": "M",
}

for name in SERIES_ORDER:
    EXPECTED_FREQUENCY.setdefault(
        name,
        "D",
    )


def load_inputs() -> pd.DataFrame:
    if not INPUT_PATH.exists():
        raise FileNotFoundError(
            f"Offline input layer not found:\n"
            f"{INPUT_PATH}\n\n"
            "Run scripts/build_offline_regime_inputs.py first."
        )

    df = pd.read_csv(
        INPUT_PATH,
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
            f"Input file missing columns: "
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

    actual_series = set(
        df["Series"].unique()
    )

    expected_series = set(
        SERIES_ORDER
    )

    if actual_series != expected_series:
        raise RuntimeError(
            "31-series input set mismatch.\n"
            f"Missing: "
            f"{sorted(expected_series - actual_series)}\n"
            f"Unexpected: "
            f"{sorted(actual_series - expected_series)}"
        )

    for series_name, expected_freq in (
        EXPECTED_FREQUENCY.items()
    ):
        actual = (
            df.loc[
                df["Series"] == series_name,
                "Native_Frequency",
            ]
            .dropna()
            .unique()
            .tolist()
        )

        if actual != [expected_freq]:
            raise RuntimeError(
                f"{series_name}: frequency mismatch. "
                f"expected={expected_freq}, actual={actual}"
            )

    return df


def load_release_calendar() -> pd.DataFrame:
    if not RELEASE_CALENDAR_PATH.exists():
        raise FileNotFoundError(
            f"Frozen release calendar not found:\n"
            f"{RELEASE_CALENDAR_PATH}"
        )

    df = pd.read_parquet(
        RELEASE_CALENDAR_PATH
    )

    required = {
        "Source_Dataset",
        "Release_Key",
        "Available_Date",
        "Available_Date_Method",
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"Release calendar missing columns: "
            f"{sorted(missing)}"
        )

    df["Available_Date"] = pd.to_datetime(
        df["Available_Date"],
        errors="coerce",
    )

    df["Release_Key"] = (
        df["Release_Key"]
        .astype(str)
    )

    # No future information beyond frozen snapshot.
    df = df[
        df["Available_Date"] <= SNAPSHOT_DATE
    ].copy()

    df = (
        df
        .drop_duplicates(
            subset=[
                "Source_Dataset",
                "Release_Key",
            ],
            keep="last",
        )
        .sort_values(
            [
                "Source_Dataset",
                "Release_Key",
            ]
        )
        .reset_index(drop=True)
    )

    return df


def make_release_key(
    dates: pd.Series,
    frequency: str,
) -> pd.Series:
    dates = pd.to_datetime(
        dates,
        errors="coerce",
    )

    if frequency == "M":
        return (
            dates
            .dt.to_period("M")
            .astype(str)
        )

    if frequency == "Q":
        return (
            dates
            .dt.to_period("Q")
            .astype(str)
        )

    if frequency == "W":
        return (
            dates
            .dt.normalize()
            .dt.strftime("%Y-%m-%d")
        )

    raise ValueError(
        f"Unsupported release-key frequency: "
        f"{frequency}"
    )


def build_release_aware(
    raw: pd.DataFrame,
    calendar: pd.DataFrame,
) -> pd.DataFrame:
    pieces = []

    # -------------------------------------------------------------
    # Macro series:
    # use frozen notebook's exact release calendar
    # -------------------------------------------------------------

    for series_name, dataset in (
        MACRO_DATASET.items()
    ):
        temp = raw[
            raw["Series"] == series_name
        ].copy()

        frequency = (
            EXPECTED_FREQUENCY[
                series_name
            ]
        )

        temp["Source_Dataset"] = dataset

        temp["Release_Key"] = (
            make_release_key(
                temp["Reference_Date"],
                frequency,
            )
        )

        lookup = calendar[
            calendar["Source_Dataset"]
            == dataset
        ][
            [
                "Release_Key",
                "Available_Date",
                "Available_Date_Method",
            ]
        ].copy()

        lookup = lookup.rename(
            columns={
                "Available_Date":
                    "Available_Date_Final",

                "Available_Date_Method":
                    "Availability_Method",
            }
        )

        temp = temp.merge(
            lookup,
            on="Release_Key",
            how="left",
            validate="many_to_one",
        )

        pieces.append(temp)

    # -------------------------------------------------------------
    # Daily market / financial series
    # -------------------------------------------------------------

    macro_names = set(
        MACRO_DATASET.keys()
    )

    daily_names = [
        name
        for name in SERIES_ORDER
        if name not in macro_names
    ]

    for series_name in daily_names:
        temp = raw[
            raw["Series"] == series_name
        ].copy()

        temp["Source_Dataset"] = (
            "External_Daily"
        )

        temp["Release_Key"] = pd.NA

        if series_name == "Fed_Funds_Rate":
            temp["Available_Date_Final"] = (
                temp["Reference_Date"]
                .apply(
                    lambda x:
                        x + US_BUSINESS_DAY
                )
            )

            temp["Availability_Method"] = (
                "next_business_day_rule"
            )

        else:
            temp["Available_Date_Final"] = (
                temp["Reference_Date"]
            )

            temp["Availability_Method"] = (
                "native_EOD"
            )

        pieces.append(temp)

    result = pd.concat(
        pieces,
        ignore_index=True,
    )

    result["Reference_Date"] = pd.to_datetime(
        result["Reference_Date"],
        errors="coerce",
    )

    result["Available_Date_Final"] = (
        pd.to_datetime(
            result["Available_Date_Final"],
            errors="coerce",
        )
    )

    result["Value"] = pd.to_numeric(
        result["Value"],
        errors="coerce",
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


def run_release_aware_qa(
    df: pd.DataFrame,
) -> None:
    series_count = (
        df["Series"].nunique()
    )

    duplicates = int(
        df.duplicated(
            subset=[
                "Series",
                "Reference_Date",
            ]
        ).sum()
    )

    invalid_dates = int(
        (
            df["Available_Date_Final"].notna()
            &
            (
                df["Available_Date_Final"]
                < df["Reference_Date"]
            )
        ).sum()
    )

    print()
    print("=" * 90)
    print("RELEASE-AWARE QA")
    print("=" * 90)

    checks = [
        (
            "31 target series",
            series_count,
            31,
        ),
        (
            "Duplicate observations",
            duplicates,
            0,
        ),
        (
            "Invalid availability dates",
            invalid_dates,
            0,
        ),
    ]

    failed = False

    for label, actual, expected in checks:
        status = (
            "PASS"
            if actual == expected
            else "FAIL"
        )

        print(
            f"{status:<5} "
            f"{label:<32} "
            f"actual={actual} "
            f"expected={expected}"
        )

        if actual != expected:
            failed = True

    missing_available = (
        df.groupby("Series")[
            "Available_Date_Final"
        ]
        .apply(
            lambda x:
                int(x.notna().sum())
        )
    )

    zero_available = (
        missing_available[
            missing_available == 0
        ]
        .index
        .tolist()
    )

    if zero_available:
        print(
            "FAIL  Series with no usable "
            "availability dates:",
            zero_available,
        )
        failed = True
    else:
        print(
            "PASS  Every series has usable "
            "availability dates."
        )

    if failed:
        raise RuntimeError(
            "Release-aware QA failed."
        )


def build_daily_asof_view(
    data: pd.DataFrame,
) -> tuple[
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
]:
    clean = data[
        data["Value"].notna()
        &
        data["Available_Date_Final"].notna()
    ].copy()

    clean["Reference_Date"] = (
        pd.to_datetime(
            clean["Reference_Date"],
            errors="coerce",
        )
        .astype("datetime64[ns]")
    )

    clean["Available_Date_Final"] = (
        pd.to_datetime(
            clean["Available_Date_Final"],
            errors="coerce",
        )
        .astype("datetime64[ns]")
    )

    anchor_dates = (
        clean.loc[
            clean["Series"]
            == "Nasdaq100_Futures",
            "Reference_Date",
        ]
        .dropna()
        .drop_duplicates()
        .sort_values()
    )

    if anchor_dates.empty:
        raise RuntimeError(
            "Nasdaq100_Futures anchor dates are empty."
        )

    calendar = pd.DataFrame({
        "Date":
            anchor_dates.reset_index(
                drop=True
            )
    })

    calendar["Date"] = (
        pd.to_datetime(
            calendar["Date"],
            errors="coerce",
        )
        .astype("datetime64[ns]")
    )

    calendar = (
        calendar
        .dropna(subset=["Date"])
        .sort_values("Date")
        .reset_index(drop=True)
    )

    values = calendar.copy()
    available_dates = calendar.copy()
    reference_dates = calendar.copy()

    for series_name in SERIES_ORDER:
        events = clean[
            clean["Series"] == series_name
        ][
            [
                "Available_Date_Final",
                "Reference_Date",
                "Value",
            ]
        ].copy()

        if events.empty:
            values[series_name] = np.nan
            available_dates[series_name] = pd.NaT
            reference_dates[series_name] = pd.NaT
            continue

        events = (
            events
            .sort_values(
                [
                    "Available_Date_Final",
                    "Reference_Date",
                ]
            )
            .drop_duplicates(
                subset=[
                    "Available_Date_Final"
                ],
                keep="last",
            )
            .reset_index(drop=True)
        )

        matched = pd.merge_asof(
            calendar,
            events,
            left_on="Date",
            right_on="Available_Date_Final",
            direction="backward",
            allow_exact_matches=True,
        )

        values[series_name] = (
            matched["Value"].values
        )

        available_dates[series_name] = (
            matched[
                "Available_Date_Final"
            ].values
        )

        reference_dates[series_name] = (
            matched[
                "Reference_Date"
            ].values
        )

    return (
        values,
        available_dates,
        reference_dates,
    )


def build_period_snapshot(
    daily_view: pd.DataFrame,
    frequency: str,
) -> pd.DataFrame:
    temp = daily_view.copy()

    temp["Date"] = pd.to_datetime(
        temp["Date"]
    )

    temp = (
        temp
        .sort_values("Date")
        .set_index("Date")
    )

    if frequency == "M":
        rule = "ME"

    elif frequency == "Q":
        rule = "QE"

    elif frequency == "W":
        rule = "W-FRI"

    else:
        raise ValueError(
            "frequency must be W, M, or Q"
        )

    asof_date = (
        temp.index
        .to_series()
        .resample(rule)
        .max()
    )

    result = (
        temp
        .resample(rule)
        .last()
    )

    result.insert(
        0,
        "AsOf_Date",
        asof_date,
    )

    result.index.name = "Period_End"

    return result.reset_index()


def verify_expected_shapes(
    daily: pd.DataFrame,
    monthly: pd.DataFrame,
) -> None:
    daily_check = (
        daily
        .dropna(subset=["Date"])
        .sort_values("Date")
        .drop_duplicates(
            subset=["Date"],
            keep="last",
        )
        .set_index("Date")
    )

    monthly_check = (
        monthly
        .dropna(subset=["AsOf_Date"])
        .sort_values("AsOf_Date")
        .drop_duplicates(
            subset=["AsOf_Date"],
            keep="last",
        )
        .set_index("AsOf_Date")
    )

    print()
    print("=" * 90)
    print("FROZEN VIEW SHAPE VERIFICATION")
    print("=" * 90)

    print(
        "Daily:",
        daily_check.index.min(),
        "→",
        daily_check.index.max(),
        "|",
        daily_check.shape,
    )

    print(
        "Monthly:",
        monthly_check.index.min(),
        "→",
        monthly_check.index.max(),
        "|",
        monthly_check.shape,
    )

    expected_daily_shape = (
        6568,
        31,
    )

    expected_monthly_shape = (
        313,
        32,
    )

    if daily_check.shape != expected_daily_shape:
        raise RuntimeError(
            "Daily shape mismatch: "
            f"expected={expected_daily_shape}, "
            f"actual={daily_check.shape}"
        )

    if monthly_check.shape != expected_monthly_shape:
        raise RuntimeError(
            "Monthly shape mismatch: "
            f"expected={expected_monthly_shape}, "
            f"actual={monthly_check.shape}"
        )

    if (
        daily_check.index.min()
        != pd.Timestamp("2000-09-18")
    ):
        raise RuntimeError(
            "Daily start date mismatch."
        )

    if (
        daily_check.index.max()
        != pd.Timestamp("2026-09-23")
    ):
        raise RuntimeError(
            "Daily end date mismatch."
        )

    if (
        monthly_check.index.min()
        != pd.Timestamp("2000-09-29")
    ):
        raise RuntimeError(
            "Monthly start date mismatch."
        )

    if (
        monthly_check.index.max()
        != pd.Timestamp("2026-09-23")
    ):
        raise RuntimeError(
            "Monthly end date mismatch."
        )

    missing = [
        name
        for name in SERIES_ORDER
        if name not in monthly_check.columns
    ]

    if missing:
        raise RuntimeError(
            f"Monthly missing target series: "
            f"{missing}"
        )

    print()
    print(
        "PASS: daily/monthly dimensions and "
        "date ranges match the frozen notebook."
    )


def compare_numeric_views(
    name: str,
    generated: pd.DataFrame,
    baseline_path: Path,
    date_columns: list[str],
) -> None:
    if not baseline_path.exists():
        print()
        print(
            f"{name}: baseline parquet not found; "
            "exact local comparison skipped."
        )
        return

    baseline = pd.read_parquet(
        baseline_path
    )

    generated = generated.copy()

    for col in date_columns:
        baseline[col] = pd.to_datetime(
            baseline[col],
            errors="coerce",
        )

        generated[col] = pd.to_datetime(
            generated[col],
            errors="coerce",
        )

    baseline = baseline.reset_index(
        drop=True
    )

    generated = generated.reset_index(
        drop=True
    )

    print()
    print("=" * 90)
    print(
        f"{name.upper()} EXACT LOCAL BASELINE COMPARISON"
    )
    print("=" * 90)

    if baseline.shape != generated.shape:
        raise RuntimeError(
            f"{name}: shape mismatch. "
            f"baseline={baseline.shape}, "
            f"generated={generated.shape}"
        )

    if list(baseline.columns) != list(
        generated.columns
    ):
        raise RuntimeError(
            f"{name}: column order mismatch."
        )

    for col in date_columns:
        same = baseline[col].equals(
            generated[col]
        )

        print(
            f"{'PASS' if same else 'FAIL':<5} "
            f"{col}"
        )

        if not same:
            raise RuntimeError(
                f"{name}: date column mismatch: "
                f"{col}"
            )

    overall_max_diff = 0.0
    total_mismatches = 0

    for col in SERIES_ORDER:
        a = pd.to_numeric(
            baseline[col],
            errors="coerce",
        ).to_numpy(dtype=float)

        b = pd.to_numeric(
            generated[col],
            errors="coerce",
        ).to_numpy(dtype=float)

        close = np.isclose(
            a,
            b,
            rtol=1e-10,
            atol=1e-10,
            equal_nan=True,
        )

        mismatches = int(
            (~close).sum()
        )

        valid = (
            np.isfinite(a)
            & np.isfinite(b)
        )

        if valid.any():
            max_diff = float(
                np.max(
                    np.abs(
                        a[valid]
                        - b[valid]
                    )
                )
            )
        else:
            max_diff = 0.0

        overall_max_diff = max(
            overall_max_diff,
            max_diff,
        )

        total_mismatches += mismatches

        if mismatches:
            print(
                f"FAIL  {col:<28} "
                f"mismatches={mismatches} "
                f"max_abs_diff={max_diff:.3e}"
            )

    if total_mismatches:
        raise RuntimeError(
            f"{name}: numeric comparison failed "
            f"with {total_mismatches} mismatches."
        )

    print(
        f"PASS  All 31 numeric series "
        f"match within tolerance."
    )

    print(
        f"Maximum absolute difference: "
        f"{overall_max_diff:.3e}"
    )


def save_outputs(
    release_aware: pd.DataFrame,
    daily: pd.DataFrame,
    monthly: pd.DataFrame,
    daily_available: pd.DataFrame,
    daily_reference: pd.DataFrame,
) -> None:
    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    release_aware.to_parquet(
        OUTPUT_DIR
        / "release_aware_31.parquet",
        index=False,
    )

    daily.to_parquet(
        OUTPUT_DIR
        / "regime_daily.parquet",
        index=False,
    )

    monthly.to_parquet(
        OUTPUT_DIR
        / "regime_monthly.parquet",
        index=False,
    )

    daily_available.to_parquet(
        OUTPUT_DIR
        / "regime_daily_source_available.parquet",
        index=False,
    )

    daily_reference.to_parquet(
        OUTPUT_DIR
        / "regime_daily_source_reference.parquet",
        index=False,
    )

    monthly.to_csv(
        OUTPUT_DIR
        / "regime_monthly.csv",
        index=False,
        encoding="utf-8-sig",
    )


def main() -> None:
    print("=" * 90)
    print(
        "BUILD OFFLINE RELEASE-AWARE REGIME VIEWS"
    )
    print("=" * 90)

    raw = load_inputs()

    release_calendar = (
        load_release_calendar()
    )

    print()
    print(
        "Offline input series:",
        raw["Series"].nunique(),
    )

    print(
        "Frozen release calendar rows:",
        len(release_calendar),
    )

    print(
        "Frozen release calendar datasets:",
        release_calendar[
            "Source_Dataset"
        ].nunique(),
    )

    release_aware = (
        build_release_aware(
            raw,
            release_calendar,
        )
    )

    run_release_aware_qa(
        release_aware
    )

    (
        daily,
        daily_available,
        daily_reference,
    ) = build_daily_asof_view(
        release_aware
    )

    monthly = build_period_snapshot(
        daily,
        "M",
    )

    verify_expected_shapes(
        daily,
        monthly,
    )

    # -------------------------------------------------------------
    # Compare against the original locally generated frozen views.
    # We do NOT overwrite them.
    # -------------------------------------------------------------

    compare_numeric_views(
        name="daily",
        generated=daily,
        baseline_path=BASELINE_DAILY_PATH,
        date_columns=["Date"],
    )

    compare_numeric_views(
        name="monthly",
        generated=monthly,
        baseline_path=BASELINE_MONTHLY_PATH,
        date_columns=[
            "Period_End",
            "AsOf_Date",
        ],
    )

    save_outputs(
        release_aware,
        daily,
        monthly,
        daily_available,
        daily_reference,
    )

    print()
    print("=" * 90)
    print("OUTPUT")
    print("=" * 90)

    print(OUTPUT_DIR)

    print()
    print(
        "PASS: frozen release-aware daily/monthly "
        "views reproduced offline."
    )


if __name__ == "__main__":
    main()