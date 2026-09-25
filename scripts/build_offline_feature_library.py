from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT / "data"

VIEW_DIR = (
    DATA_DIR
    / "processed"
    / "offline_regime_views"
)

DAILY_PATH = (
    VIEW_DIR
    / "regime_daily.parquet"
)

MONTHLY_PATH = (
    VIEW_DIR
    / "regime_monthly.parquet"
)

OUTPUT_DIR = (
    DATA_DIR
    / "processed"
    / "offline_regime_features"
)

BASELINE_DIR = (
    DATA_DIR
    / "features"
    / "regime_v2"
)

BASELINE_FEATURE_PATH = (
    BASELINE_DIR
    / "feature_library_93.parquet"
)

BASELINE_REGISTRY_PATH = (
    BASELINE_DIR
    / "feature_registry.parquet"
)

BASELINE_MACRO_PATH = (
    BASELINE_DIR
    / "macro_features_75.parquet"
)

BASELINE_MARKET_PATH = (
    BASELINE_DIR
    / "market_confirmation_18.parquet"
)


# ---------------------------------------------------------------------
# Helpers copied from the frozen notebook
# ---------------------------------------------------------------------

def safe_log_change(
    series,
    periods=1,
):
    s = pd.to_numeric(
        series,
        errors="coerce",
    )

    result = (
        np.log(
            s / s.shift(periods)
        )
        * 100
    )

    return result.replace(
        [np.inf, -np.inf],
        np.nan,
    )


def trailing_zscore(
    series,
    window=12,
    min_periods=6,
):
    s = pd.to_numeric(
        series,
        errors="coerce",
    )

    mean = s.rolling(
        window=window,
        min_periods=min_periods,
    ).mean()

    std = s.rolling(
        window=window,
        min_periods=min_periods,
    ).std()

    return (
        (s - mean)
        / std.replace(0, np.nan)
    )


def rolling_slope(
    series,
    window=3,
):
    s = pd.to_numeric(
        series,
        errors="coerce",
    )

    def calc_slope(values):
        if np.isnan(values).any():
            return np.nan

        x = np.arange(
            len(values)
        )

        return np.polyfit(
            x,
            values,
            1,
        )[0]

    return (
        s
        .rolling(window)
        .apply(
            calc_slope,
            raw=True,
        )
    )


def trailing_ma_gap(
    series,
    window=12,
    min_periods=6,
):
    s = pd.to_numeric(
        series,
        errors="coerce",
    )

    ma = s.rolling(
        window=window,
        min_periods=min_periods,
    ).mean()

    return (
        (s / ma) - 1
    ) * 100


# ---------------------------------------------------------------------
# Load exact offline daily/monthly views
# ---------------------------------------------------------------------

def load_views():
    if not DAILY_PATH.exists():
        raise FileNotFoundError(
            f"Offline daily view missing:\n"
            f"{DAILY_PATH}"
        )

    if not MONTHLY_PATH.exists():
        raise FileNotFoundError(
            f"Offline monthly view missing:\n"
            f"{MONTHLY_PATH}"
        )

    daily = pd.read_parquet(
        DAILY_PATH
    )

    monthly = pd.read_parquet(
        MONTHLY_PATH
    )

    daily["Date"] = pd.to_datetime(
        daily["Date"],
        errors="coerce",
    )

    monthly["AsOf_Date"] = pd.to_datetime(
        monthly["AsOf_Date"],
        errors="coerce",
    )

    daily = (
        daily
        .dropna(subset=["Date"])
        .sort_values("Date")
        .drop_duplicates(
            subset=["Date"],
            keep="last",
        )
        .set_index("Date")
    )

    monthly = (
        monthly
        .dropna(subset=["AsOf_Date"])
        .sort_values("AsOf_Date")
        .drop_duplicates(
            subset=["AsOf_Date"],
            keep="last",
        )
        .set_index("AsOf_Date")
    )

    return daily, monthly


# ---------------------------------------------------------------------
# Feature library
# ---------------------------------------------------------------------

def build_feature_library(
    daily,
    monthly,
):
    # -------------------------------------------------------------
    # Daily financial state -> monthly
    # -------------------------------------------------------------

    YIELD_SERIES = [
        "US_2Y",
        "US_5Y",
        "US_10Y",
        "US_20Y",
        "US_30Y",
        "US_2Y10Y_Spread",
        "US_10Y_TIPS_Real_Yield",
        "US_5Y5Y_Forward_Inflation",
    ]

    RISK_SERIES = [
        "VIX",
        "MOVE",
        "SKEW",
    ]

    daily_yield_level = (
        daily[
            YIELD_SERIES
        ]
        .rolling(
            window=20,
            min_periods=10,
        )
        .mean()
    )

    daily_risk_level = (
        daily[
            RISK_SERIES
        ]
        .rolling(
            window=20,
            min_periods=10,
        )
        .median()
    )

    analysis_dates = monthly.index

    yield_monthly = (
        daily_yield_level
        .reindex(
            analysis_dates,
            method="ffill",
        )
    )

    risk_monthly = (
        daily_risk_level
        .reindex(
            analysis_dates,
            method="ffill",
        )
    )

    print()
    print(
        "Yield matrix:",
        yield_monthly.shape,
    )

    print(
        "Risk matrix:",
        risk_monthly.shape,
    )

    # -------------------------------------------------------------
    # Initialize feature library
    # -------------------------------------------------------------

    features = pd.DataFrame(
        index=monthly.index
    )

    feature_meta = []

    def add_features(
        raw_series,
        block,
        level,
        direction,
        momentum,
        level_definition,
        direction_definition,
        momentum_definition,
    ):
        feature_names = {
            "Level":
                f"{raw_series}__L",

            "Direction":
                f"{raw_series}__D",

            "Momentum":
                f"{raw_series}__M",
        }

        features[
            feature_names["Level"]
        ] = level

        features[
            feature_names["Direction"]
        ] = direction

        features[
            feature_names["Momentum"]
        ] = momentum

        feature_meta.extend([
            {
                "Raw_Series":
                    raw_series,

                "Block":
                    block,

                "Feature_Type":
                    "Level",

                "Feature":
                    feature_names["Level"],

                "Definition":
                    level_definition,
            },
            {
                "Raw_Series":
                    raw_series,

                "Block":
                    block,

                "Feature_Type":
                    "Direction",

                "Feature":
                    feature_names["Direction"],

                "Definition":
                    direction_definition,
            },
            {
                "Raw_Series":
                    raw_series,

                "Block":
                    block,

                "Feature_Type":
                    "Momentum",

                "Feature":
                    feature_names["Momentum"],

                "Definition":
                    momentum_definition,
            },
        ])

    # -------------------------------------------------------------
    # CPI / PPI / PCE
    # -------------------------------------------------------------

    inflation_yoy = [
        "CPI_Headline_YoY",
        "CPI_Core_YoY",
        "PPI_Headline_YoY",
        "PPI_Core_YoY",
        "PCE_Headline_YoY",
        "PCE_Core_YoY",
    ]

    for col in inflation_yoy:
        s = (
            pd.to_numeric(
                monthly[col],
                errors="coerce",
            )
            * 100
        )

        add_features(
            raw_series=col,
            block="Inflation",
            level=s,
            direction=s.diff(1),
            momentum=s.diff(3),
            level_definition=
                "YoY inflation rate (%)",
            direction_definition=
                "1-month change in YoY inflation (pp)",
            momentum_definition=
                "3-month change in YoY inflation (pp)",
        )

    # -------------------------------------------------------------
    # Inflation expectations
    # -------------------------------------------------------------

    col = "US_5Y5Y_Forward_Inflation"

    s = yield_monthly[col]

    add_features(
        raw_series=col,
        block="Inflation",
        level=s,
        direction=s.diff(1) * 100,
        momentum=s.diff(3) * 100,
        level_definition=
            "20-day mean 5Y5Y inflation expectation (%)",
        direction_definition=
            "1-month change (bp)",
        momentum_definition=
            "3-month change (bp)",
    )

    # -------------------------------------------------------------
    # GDP
    # -------------------------------------------------------------

    for col in [
        "GDP_Nominal_YoY",
        "GDP_Real_YoY",
    ]:
        s = (
            pd.to_numeric(
                monthly[col],
                errors="coerce",
            )
            * 100
        )

        add_features(
            raw_series=col,
            block="Growth",
            level=s,
            direction=s.diff(3),
            momentum=s.diff(6),
            level_definition=
                "GDP YoY growth (%)",
            direction_definition=
                "Change vs ~1 quarter earlier (pp)",
            momentum_definition=
                "Change vs ~2 quarters earlier (pp)",
        )

    # -------------------------------------------------------------
    # PMI
    # -------------------------------------------------------------

    for col in [
        "ISM_Manufacturing_PMI",
        "ISM_Services_PMI",
    ]:
        s = pd.to_numeric(
            monthly[col],
            errors="coerce",
        )

        add_features(
            raw_series=col,
            block="Growth",
            level=s - 50,
            direction=s.diff(1),
            momentum=rolling_slope(
                s,
                window=3,
            ),
            level_definition=
                "PMI minus 50",
            direction_definition=
                "1-month PMI change",
            momentum_definition=
                "3-month linear slope",
        )

    # -------------------------------------------------------------
    # Initial claims
    # -------------------------------------------------------------

    col = "Initial_Claims_4W_MA"

    claims = pd.to_numeric(
        monthly[col],
        errors="coerce",
    )

    log_claims = np.log(
        claims
    )

    add_features(
        raw_series=col,
        block="Growth",
        level=trailing_zscore(
            log_claims,
            window=12,
            min_periods=6,
        ),
        direction=safe_log_change(
            claims,
            periods=1,
        ),
        momentum=safe_log_change(
            claims,
            periods=3,
        ),
        level_definition=
            "12-month trailing z-score of log claims",
        direction_definition=
            "1-month log change (%)",
        momentum_definition=
            "3-month log change (%)",
    )

    # -------------------------------------------------------------
    # Unemployment
    # -------------------------------------------------------------

    col = "Unemployment_Rate"

    s = pd.to_numeric(
        monthly[col],
        errors="coerce",
    )

    add_features(
        raw_series=col,
        block="Growth",
        level=s,
        direction=s.diff(3),
        momentum=s.diff(6),
        level_definition=
            "Unemployment rate (%)",
        direction_definition=
            "3-month change (pp)",
        momentum_definition=
            "6-month change (pp)",
    )

    # -------------------------------------------------------------
    # Treasury yields
    # -------------------------------------------------------------

    treasury_yields = [
        "US_2Y",
        "US_5Y",
        "US_10Y",
        "US_20Y",
        "US_30Y",
    ]

    for col in treasury_yields:
        s = yield_monthly[col]

        add_features(
            raw_series=col,
            block="Financial_Conditions",
            level=s,
            direction=s.diff(1) * 100,
            momentum=s.diff(3) * 100,
            level_definition=
                "20-day average yield (%)",
            direction_definition=
                "1-month yield change (bp)",
            momentum_definition=
                "3-month yield change (bp)",
        )

    # -------------------------------------------------------------
    # 2s10s
    # -------------------------------------------------------------

    col = "US_2Y10Y_Spread"

    s = yield_monthly[col]

    add_features(
        raw_series=col,
        block="Financial_Conditions",
        level=s,
        direction=s.diff(1) * 100,
        momentum=s.diff(3) * 100,
        level_definition=
            "20-day average 10Y-2Y spread (%)",
        direction_definition=
            "1-month steepening / flattening (bp)",
        momentum_definition=
            "3-month steepening / flattening (bp)",
    )

    # -------------------------------------------------------------
    # Real yield
    # -------------------------------------------------------------

    col = "US_10Y_TIPS_Real_Yield"

    s = yield_monthly[col]

    add_features(
        raw_series=col,
        block="Financial_Conditions",
        level=s,
        direction=s.diff(1) * 100,
        momentum=s.diff(3) * 100,
        level_definition=
            "20-day average real yield (%)",
        direction_definition=
            "1-month real-yield change (bp)",
        momentum_definition=
            "3-month real-yield change (bp)",
    )

    # -------------------------------------------------------------
    # Fed Funds
    # -------------------------------------------------------------

    col = "Fed_Funds_Rate"

    s = pd.to_numeric(
        monthly[col],
        errors="coerce",
    )

    add_features(
        raw_series=col,
        block="Financial_Conditions",
        level=s,
        direction=s.diff(1) * 100,
        momentum=s.diff(3) * 100,
        level_definition=
            "Fed Funds rate (%)",
        direction_definition=
            "1-month change (bp)",
        momentum_definition=
            "3-month cumulative change (bp)",
    )

    # -------------------------------------------------------------
    # Volatility / tail risk
    # -------------------------------------------------------------

    for col in [
        "VIX",
        "MOVE",
        "SKEW",
    ]:
        s = risk_monthly[col]

        add_features(
            raw_series=col,
            block="Financial_Conditions",
            level=s,
            direction=safe_log_change(
                s,
                periods=1,
            ),
            momentum=safe_log_change(
                s,
                periods=3,
            ),
            level_definition=
                "20-trading-day median",
            direction_definition=
                "1-month log change (%)",
            momentum_definition=
                "3-month log change (%)",
        )

    # -------------------------------------------------------------
    # DXY
    # -------------------------------------------------------------

    col = "DXY"

    s = pd.to_numeric(
        monthly[col],
        errors="coerce",
    )

    add_features(
        raw_series=col,
        block="Financial_Conditions",
        level=trailing_ma_gap(
            s,
            window=12,
            min_periods=6,
        ),
        direction=safe_log_change(
            s,
            periods=1,
        ),
        momentum=safe_log_change(
            s,
            periods=3,
        ),
        level_definition=
            "% deviation from 12-month trailing MA",
        direction_definition=
            "1-month log return (%)",
        momentum_definition=
            "3-month log return (%)",
    )

    # -------------------------------------------------------------
    # Market confirmation
    # -------------------------------------------------------------

    market_series = [
        "Nasdaq100_Futures",
        "Gold_Futures",
        "Silver_Futures",
        "Copper_Futures",
        "Natural_Gas_Futures",
        "Wheat_Futures",
    ]

    for col in market_series:
        s = pd.to_numeric(
            monthly[col],
            errors="coerce",
        )

        add_features(
            raw_series=col,
            block="Market_Confirmation",
            level=trailing_ma_gap(
                s,
                window=12,
                min_periods=6,
            ),
            direction=safe_log_change(
                s,
                periods=1,
            ),
            momentum=safe_log_change(
                s,
                periods=3,
            ),
            level_definition=
                "% deviation from 12-month trailing MA",
            direction_definition=
                "1-month log return (%)",
            momentum_definition=
                "3-month log return (%)",
        )

    feature_registry = pd.DataFrame(
        feature_meta
    )

    return (
        features,
        feature_registry,
        yield_monthly,
        risk_monthly,
    )


# ---------------------------------------------------------------------
# QA
# ---------------------------------------------------------------------

def run_feature_qa(
    features,
    feature_registry,
):
    n_raw = (
        feature_registry[
            "Raw_Series"
        ]
        .nunique()
    )

    n_features = (
        features.shape[1]
    )

    count_per_series = (
        feature_registry
        .groupby("Raw_Series")
        ["Feature"]
        .count()
    )

    bad = (
        count_per_series[
            count_per_series != 3
        ]
    )

    print()
    print("=" * 90)
    print("FEATURE LIBRARY QA")
    print("=" * 90)

    print(
        "Raw variables:",
        n_raw,
    )

    print(
        "Features:",
        n_features,
    )

    print(
        "Incorrect L/D/M counts:",
        len(bad),
    )

    if n_raw != 31:
        raise RuntimeError(
            "Raw variable count != 31"
        )

    if n_features != 93:
        raise RuntimeError(
            "Feature count != 93"
        )

    if len(bad) != 0:
        raise RuntimeError(
            "Some variables do not have "
            "exactly 3 features."
        )

    macro_feature_names = (
        feature_registry.loc[
            feature_registry["Block"]
            != "Market_Confirmation",
            "Feature",
        ]
        .tolist()
    )

    market_feature_names = (
        feature_registry.loc[
            feature_registry["Block"]
            == "Market_Confirmation",
            "Feature",
        ]
        .tolist()
    )

    macro_features = (
        features[
            macro_feature_names
        ]
        .copy()
    )

    market_confirmation = (
        features[
            market_feature_names
        ]
        .copy()
    )

    print()
    print(
        "Macro features:",
        macro_features.shape[1],
    )

    print(
        "Market confirmation features:",
        market_confirmation.shape[1],
    )

    if macro_features.shape[1] != 75:
        raise RuntimeError(
            "Macro feature count != 75"
        )

    if market_confirmation.shape[1] != 18:
        raise RuntimeError(
            "Market feature count != 18"
        )

    def get_block_features(
        block,
    ):
        cols = (
            feature_registry.loc[
                feature_registry["Block"]
                == block,
                "Feature",
            ]
            .tolist()
        )

        return features[
            cols
        ].copy()

    growth_features = (
        get_block_features(
            "Growth"
        )
    )

    inflation_features = (
        get_block_features(
            "Inflation"
        )
    )

    financial_features = (
        get_block_features(
            "Financial_Conditions"
        )
    )

    print()
    print(
        "Growth:",
        growth_features.shape,
    )

    print(
        "Inflation:",
        inflation_features.shape,
    )

    print(
        "Financial Conditions:",
        financial_features.shape,
    )

    feature_qa = pd.DataFrame({
        "Missing":
            features.isna().sum(),

        "Missing_Pct":
            features.isna().mean()
            * 100,

        "Infinity":
            np.isinf(
                features
            ).sum(),

        "Unique":
            features.nunique(
                dropna=True
            ),

        "Mean":
            features.mean(),

        "Std":
            features.std(),

        "Min":
            features.min(),

        "Max":
            features.max(),
    })

    all_nan = int(
        (
            feature_qa["Missing"]
            == len(features)
        ).sum()
    )

    constant = int(
        (
            feature_qa["Unique"]
            <= 1
        ).sum()
    )

    infinity = int(
        (
            feature_qa["Infinity"]
            > 0
        ).sum()
    )

    print()
    print(
        "All NaN:",
        all_nan,
    )

    print(
        "Constant:",
        constant,
    )

    print(
        "Infinity:",
        infinity,
    )

    if (
        all_nan != 0
        or constant != 0
        or infinity != 0
    ):
        raise RuntimeError(
            "Basic feature QA failed."
        )

    macro_coverage = (
        macro_features
        .notna()
        .mean(axis=1)
        * 100
    )

    print()

    for threshold in [
        80,
        90,
        95,
        100,
    ]:
        mask = (
            macro_coverage
            >= threshold
        )

        if mask.any():
            print(
                f"{threshold}% coverage |",
                macro_features.index[
                    mask
                ].min(),
                "→",
                macro_features.index[
                    mask
                ].max(),
                "| months:",
                int(mask.sum()),
            )

    macro_complete = (
        macro_features
        .dropna()
    )

    print()
    print(
        "Complete observations:",
        len(macro_complete),
    )

    macro_corr = (
        macro_complete
        .corr()
    )

    high_corr_count = 0

    columns = macro_corr.columns

    for i in range(
        len(columns)
    ):
        for j in range(
            i + 1,
            len(columns)
        ):
            value = (
                macro_corr
                .iloc[i, j]
            )

            if abs(value) >= 0.85:
                high_corr_count += 1

    print(
        "|corr| >= 0.85:",
        high_corr_count,
    )

    print()
    print(
        "FEATURE LIBRARY QA: PASS"
    )

    return (
        macro_features,
        market_confirmation,
        feature_qa,
    )


# ---------------------------------------------------------------------
# Exact frozen comparison
# ---------------------------------------------------------------------

def compare_numeric_frame(
    name,
    generated,
    baseline_path,
    date_column,
):
    if not baseline_path.exists():
        print()
        print(
            f"{name}: local frozen baseline "
            "not found; comparison skipped."
        )
        return

    baseline = pd.read_parquet(
        baseline_path
    )

    generated = generated.copy()

    if generated.index.name is not None:
        generated = (
            generated
            .reset_index()
        )

    if (
        date_column not in generated.columns
        and "AsOf_Date" in generated.columns
    ):
        generated = generated.rename(
            columns={
                "AsOf_Date":
                    date_column,
            }
        )

    baseline[date_column] = pd.to_datetime(
        baseline[date_column],
        errors="coerce",
    )

    generated[date_column] = pd.to_datetime(
        generated[date_column],
        errors="coerce",
    )

    baseline = (
        baseline
        .sort_values(date_column)
        .reset_index(drop=True)
    )

    generated = (
        generated
        .sort_values(date_column)
        .reset_index(drop=True)
    )

    print()
    print("=" * 90)
    print(
        f"{name.upper()} EXACT LOCAL BASELINE COMPARISON"
    )
    print("=" * 90)

    if baseline.shape != generated.shape:
        raise RuntimeError(
            f"{name}: shape mismatch "
            f"baseline={baseline.shape}, "
            f"generated={generated.shape}"
        )

    if list(
        baseline.columns
    ) != list(
        generated.columns
    ):
        print(
            "Baseline columns:",
            list(baseline.columns),
        )

        print(
            "Generated columns:",
            list(generated.columns),
        )

        raise RuntimeError(
            f"{name}: column order mismatch."
        )

    if not baseline[
        date_column
    ].equals(
        generated[
            date_column
        ]
    ):
        raise RuntimeError(
            f"{name}: date mismatch."
        )

    print(
        f"PASS  {date_column}"
    )

    numeric_columns = [
        col
        for col in baseline.columns
        if col != date_column
    ]

    total_mismatches = 0
    overall_max_diff = 0.0

    for col in numeric_columns:
        a = pd.to_numeric(
            baseline[col],
            errors="coerce",
        ).to_numpy(
            dtype=float
        )

        b = pd.to_numeric(
            generated[col],
            errors="coerce",
        ).to_numpy(
            dtype=float
        )

        close = np.isclose(
            a,
            b,
            rtol=1e-10,
            atol=1e-10,
            equal_nan=True,
        )

        mismatch_count = int(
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

        total_mismatches += (
            mismatch_count
        )

        if mismatch_count:
            print(
                f"FAIL  {col:<40} "
                f"mismatches="
                f"{mismatch_count} "
                f"max_abs_diff="
                f"{max_diff:.3e}"
            )

    if total_mismatches != 0:
        raise RuntimeError(
            f"{name}: "
            f"{total_mismatches} numeric "
            "mismatches."
        )

    print(
        f"PASS  All numeric columns "
        f"match within tolerance."
    )

    print(
        "Maximum absolute difference:",
        f"{overall_max_diff:.3e}",
    )


def compare_registry(
    generated_registry,
):
    if not BASELINE_REGISTRY_PATH.exists():
        print()
        print(
            "Feature registry baseline "
            "not found; comparison skipped."
        )
        return

    baseline = pd.read_parquet(
        BASELINE_REGISTRY_PATH
    )

    generated = (
        generated_registry
        .reset_index(drop=True)
    )

    baseline = (
        baseline
        .reset_index(drop=True)
    )

    print()
    print("=" * 90)
    print(
        "FEATURE REGISTRY EXACT COMPARISON"
    )
    print("=" * 90)

    if baseline.shape != generated.shape:
        raise RuntimeError(
            "Feature registry shape mismatch."
        )

    if list(
        baseline.columns
    ) != list(
        generated.columns
    ):
        raise RuntimeError(
            "Feature registry column mismatch."
        )

    if not baseline.equals(
        generated
    ):
        mismatch = (
            baseline.astype(str)
            != generated.astype(str)
        )

        print(
            "Mismatched cells:",
            int(
                mismatch
                .to_numpy()
                .sum()
            ),
        )

        raise RuntimeError(
            "Feature registry content mismatch."
        )

    print(
        "PASS: feature registry exactly matches "
        "the frozen notebook output."
    )


# ---------------------------------------------------------------------
# Save
# ---------------------------------------------------------------------

def save_outputs(
    features,
    registry,
    macro_features,
    market_confirmation,
):
    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    feature_out = (
        features
        .reset_index()
        .rename(
            columns={
                "AsOf_Date":
                    "Date",
            }
        )
    )

    feature_out.to_parquet(
        OUTPUT_DIR
        / "feature_library_93.parquet",
        index=False,
    )

    registry.to_parquet(
        OUTPUT_DIR
        / "feature_registry.parquet",
        index=False,
    )

    (
        macro_features
        .reset_index()
        .to_parquet(
            OUTPUT_DIR
            / "macro_features_75.parquet",
            index=False,
        )
    )

    (
        market_confirmation
        .reset_index()
        .to_parquet(
            OUTPUT_DIR
            / "market_confirmation_18.parquet",
            index=False,
        )
    )


def main():
    print("=" * 90)
    print(
        "BUILD OFFLINE 93-FEATURE LIBRARY"
    )
    print("=" * 90)

    daily, monthly = (
        load_views()
    )

    print()
    print(
        "Daily:",
        daily.index.min(),
        "→",
        daily.index.max(),
        "|",
        daily.shape,
    )

    print(
        "Monthly:",
        monthly.index.min(),
        "→",
        monthly.index.max(),
        "|",
        monthly.shape,
    )

    (
        features,
        feature_registry,
        yield_monthly,
        risk_monthly,
    ) = build_feature_library(
        daily,
        monthly,
    )

    (
        macro_features,
        market_confirmation,
        feature_qa,
    ) = run_feature_qa(
        features,
        feature_registry,
    )

    feature_for_compare = (
        features
        .reset_index()
        .rename(
            columns={
                "AsOf_Date":
                    "Date",
            }
        )
    )

    compare_numeric_frame(
        name="feature_library_93",
        generated=feature_for_compare,
        baseline_path=BASELINE_FEATURE_PATH,
        date_column="Date",
    )

    compare_numeric_frame(
        name="macro_features_75",
        generated=macro_features,
        baseline_path=BASELINE_MACRO_PATH,
        date_column="AsOf_Date",
    )

    compare_numeric_frame(
        name="market_confirmation_18",
        generated=market_confirmation,
        baseline_path=BASELINE_MARKET_PATH,
        date_column="AsOf_Date",
    )

    compare_registry(
        feature_registry
    )

    save_outputs(
        features,
        feature_registry,
        macro_features,
        market_confirmation,
    )

    print()
    print("=" * 90)
    print("OUTPUT")
    print("=" * 90)

    print(OUTPUT_DIR)

    print()
    print(
        "PASS: frozen 93-feature library "
        "reproduced offline."
    )


if __name__ == "__main__":
    main()