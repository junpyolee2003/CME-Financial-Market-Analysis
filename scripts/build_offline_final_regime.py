from __future__ import annotations

from itertools import permutations
from pathlib import Path

import numpy as np
import pandas as pd

from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler


ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT / "data"

FEATURE_DIR = (
    DATA_DIR
    / "processed"
    / "offline_regime_features"
)

FEATURE_PATH = (
    FEATURE_DIR
    / "feature_library_93.parquet"
)

MARKET_PATH = (
    FEATURE_DIR
    / "market_confirmation_18.parquet"
)

OUTPUT_DIR = (
    DATA_DIR
    / "processed"
    / "offline_final_regime"
)

LOCAL_FROZEN_RESULT_PATH = (
    DATA_DIR
    / "results"
    / "macro_regime"
    / "2026_monthly_macro_regime.parquet"
)


TARGET_YEAR = 2026
TRAIN_END = pd.Timestamp("2025-12-31")

FINAL_K = 4

CLUSTER_LABELS = {
    0: "Reflation_Recovery",
    1: "High_Inflation_Slowdown",
    2: "Disinflationary_Slowdown",
    3: "Overheating_Late_Expansion",
}


# =============================================================================
# LOAD
# =============================================================================

def load_feature_data():
    if not FEATURE_PATH.exists():
        raise FileNotFoundError(
            f"Missing feature library:\n{FEATURE_PATH}\n\n"
            "Run scripts/build_offline_feature_library.py first."
        )

    if not MARKET_PATH.exists():
        raise FileNotFoundError(
            f"Missing market confirmation library:\n{MARKET_PATH}"
        )

    features = pd.read_parquet(
        FEATURE_PATH
    )

    features["Date"] = pd.to_datetime(
        features["Date"],
        errors="coerce",
    )

    features = (
        features
        .dropna(subset=["Date"])
        .sort_values("Date")
        .drop_duplicates(
            subset=["Date"],
            keep="last",
        )
        .set_index("Date")
    )

    market = pd.read_parquet(
        MARKET_PATH
    )

    date_col = (
        "AsOf_Date"
        if "AsOf_Date" in market.columns
        else "Date"
    )

    market[date_col] = pd.to_datetime(
        market[date_col],
        errors="coerce",
    )

    market = (
        market
        .dropna(subset=[date_col])
        .sort_values(date_col)
        .drop_duplicates(
            subset=[date_col],
            keep="last",
        )
        .set_index(date_col)
    )

    market.index.name = "Date"

    return features, market


# =============================================================================
# TREASURY PCA
# =============================================================================

def orient_pca_to_anchors(
    score_df,
    anchor_df,
    train_end,
):
    pc_names = (
        score_df.columns.tolist()
    )

    anchor_names = (
        anchor_df.columns.tolist()
    )

    combined = pd.concat(
        [
            score_df,
            anchor_df,
        ],
        axis=1,
    )

    train = (
        combined.loc[
            combined.index <= train_end
        ]
        .dropna()
    )

    corr = (
        train[
            pc_names
            + anchor_names
        ]
        .corr()
        .loc[
            pc_names,
            anchor_names,
        ]
    )

    best_perm = None
    best_score = -np.inf

    for perm in permutations(
        pc_names
    ):
        score = sum(
            abs(
                corr.loc[
                    pc,
                    anchor,
                ]
            )
            for pc, anchor
            in zip(
                perm,
                anchor_names,
            )
        )

        if score > best_score:
            best_score = score
            best_perm = perm

    oriented = pd.DataFrame(
        index=score_df.index
    )

    mapping = []

    for pc, anchor in zip(
        best_perm,
        anchor_names,
    ):
        correlation = (
            corr.loc[
                pc,
                anchor,
            ]
        )

        sign = (
            1
            if correlation >= 0
            else -1
        )

        oriented[anchor] = (
            score_df[pc]
            * sign
        )

        mapping.append({
            "Economic_Factor":
                anchor,

            "PCA_Component":
                pc,

            "Original_Correlation":
                correlation,

            "Sign_Multiplier":
                sign,
        })

    return (
        oriented,
        pd.DataFrame(mapping),
        corr,
    )


def build_treasury_factors(
    features,
):
    yield_level_inputs = [
        "US_2Y__L",
        "US_5Y__L",
        "US_10Y__L",
        "US_20Y__L",
    ]

    yield_momentum_inputs = [
        "US_2Y__M",
        "US_5Y__M",
        "US_10Y__M",
        "US_20Y__M",
    ]

    # -----------------------------------------------------------------
    # Level PCA
    # -----------------------------------------------------------------

    level_train = (
        features.loc[
            features.index
            <= TRAIN_END,
            yield_level_inputs,
        ]
        .dropna()
    )

    level_scaler = (
        StandardScaler()
    )

    level_scaled_train = (
        level_scaler
        .fit_transform(
            level_train
        )
    )

    level_pca = PCA(
        n_components=3
    )

    level_pca.fit(
        level_scaled_train
    )

    # -----------------------------------------------------------------
    # Momentum PCA
    # -----------------------------------------------------------------

    momentum_train = (
        features.loc[
            features.index
            <= TRAIN_END,
            yield_momentum_inputs,
        ]
        .dropna()
    )

    momentum_scaler = (
        StandardScaler()
    )

    momentum_scaled_train = (
        momentum_scaler
        .fit_transform(
            momentum_train
        )
    )

    momentum_pca = PCA(
        n_components=3
    )

    momentum_pca.fit(
        momentum_scaled_train
    )

    # -----------------------------------------------------------------
    # Transform full sample
    # -----------------------------------------------------------------

    yield_factors = pd.DataFrame(
        index=features.index
    )

    level_valid = (
        features[
            yield_level_inputs
        ]
        .notna()
        .all(axis=1)
    )

    level_scaled_all = (
        level_scaler
        .transform(
            features.loc[
                level_valid,
                yield_level_inputs,
            ]
        )
    )

    level_scores = (
        level_pca
        .transform(
            level_scaled_all
        )
    )

    yield_factors.loc[
        level_valid,
        [
            "Yield_Level_PC1",
            "Yield_Level_PC2",
            "Yield_Level_PC3",
        ],
    ] = level_scores

    momentum_valid = (
        features[
            yield_momentum_inputs
        ]
        .notna()
        .all(axis=1)
    )

    momentum_scaled_all = (
        momentum_scaler
        .transform(
            features.loc[
                momentum_valid,
                yield_momentum_inputs,
            ]
        )
    )

    momentum_scores = (
        momentum_pca
        .transform(
            momentum_scaled_all
        )
    )

    yield_factors.loc[
        momentum_valid,
        [
            "Yield_Momentum_PC1",
            "Yield_Momentum_PC2",
            "Yield_Momentum_PC3",
        ],
    ] = momentum_scores

    # -----------------------------------------------------------------
    # Economic anchors: level
    # -----------------------------------------------------------------

    level_anchors = pd.DataFrame(
        index=features.index
    )

    level_anchors[
        "Yield_Level_Factor"
    ] = (
        features[
            yield_level_inputs
        ]
        .mean(axis=1)
    )

    level_anchors[
        "Yield_Slope_Factor"
    ] = (
        features[
            "US_2Y10Y_Spread__L"
        ]
    )

    level_anchors[
        "Yield_Curvature_Factor"
    ] = (
        2
        * features[
            "US_10Y__L"
        ]
        - features[
            "US_2Y__L"
        ]
        - features[
            "US_20Y__L"
        ]
    )

    (
        level_oriented,
        level_mapping,
        level_corr,
    ) = orient_pca_to_anchors(
        score_df=yield_factors[
            [
                "Yield_Level_PC1",
                "Yield_Level_PC2",
                "Yield_Level_PC3",
            ]
        ],
        anchor_df=level_anchors,
        train_end=TRAIN_END,
    )

    # -----------------------------------------------------------------
    # Economic anchors: momentum
    # -----------------------------------------------------------------

    momentum_anchors = pd.DataFrame(
        index=features.index
    )

    momentum_anchors[
        "Yield_Parallel_Momentum"
    ] = (
        features[
            yield_momentum_inputs
        ]
        .mean(axis=1)
    )

    momentum_anchors[
        "Yield_Steepening_Momentum"
    ] = (
        features[
            "US_2Y10Y_Spread__M"
        ]
    )

    momentum_anchors[
        "Yield_Curvature_Momentum"
    ] = (
        2
        * features[
            "US_10Y__M"
        ]
        - features[
            "US_2Y__M"
        ]
        - features[
            "US_20Y__M"
        ]
    )

    (
        momentum_oriented,
        momentum_mapping,
        momentum_corr,
    ) = orient_pca_to_anchors(
        score_df=yield_factors[
            [
                "Yield_Momentum_PC1",
                "Yield_Momentum_PC2",
                "Yield_Momentum_PC3",
            ]
        ],
        anchor_df=momentum_anchors,
        train_end=TRAIN_END,
    )

    yield_macro_factors = (
        pd.concat(
            [
                level_oriented,
                momentum_oriented,
            ],
            axis=1,
        )
    )

    return {
        "yield_macro_factors":
            yield_macro_factors,

        "yield_level_inputs":
            yield_level_inputs,

        "yield_momentum_inputs":
            yield_momentum_inputs,

        "level_mapping":
            level_mapping,

        "momentum_mapping":
            momentum_mapping,

        "level_variance":
            level_pca.explained_variance_ratio_,

        "momentum_variance":
            momentum_pca.explained_variance_ratio_,
    }


# =============================================================================
# ECONOMIC ENGINE STATE
# =============================================================================

def fixed_calibration_zscore(
    df,
    train_end,
):
    train = (
        df.loc[
            df.index <= train_end
        ]
    )

    mean = train.mean(
        axis=0,
        skipna=True,
    )

    std = train.std(
        axis=0,
        skipna=True,
        ddof=0,
    )

    std = std.replace(
        0,
        np.nan,
    )

    z = (
        df - mean
    ) / std

    return (
        z,
        mean,
        std,
    )


def build_macro_state(
    features,
    yield_macro_factors,
):
    growth_core = [
        "GDP_Real_YoY__L",
        "GDP_Real_YoY__M",

        "ISM_Manufacturing_PMI__L",
        "ISM_Manufacturing_PMI__M",

        "ISM_Services_PMI__L",
        "ISM_Services_PMI__M",

        "Initial_Claims_4W_MA__L",
        "Initial_Claims_4W_MA__M",

        "Unemployment_Rate__L",
        "Unemployment_Rate__M",
    ]

    inflation_core = [
        "CPI_Core_YoY__L",
        "CPI_Core_YoY__M",

        "CPI_Headline_YoY__M",

        "PCE_Core_YoY__L",
        "PCE_Core_YoY__M",

        "PCE_Headline_YoY__M",

        "US_5Y5Y_Forward_Inflation__L",
        "US_5Y5Y_Forward_Inflation__M",
    ]

    # -----------------------------------------------------------------
    # Growth
    # -----------------------------------------------------------------

    growth_input = (
        features[
            growth_core
        ]
        .copy()
    )

    (
        growth_z,
        growth_mean,
        growth_std,
    ) = fixed_calibration_zscore(
        growth_input,
        TRAIN_END,
    )

    growth_level = pd.concat(
        [
            growth_z[
                "GDP_Real_YoY__L"
            ],

            growth_z[
                "ISM_Manufacturing_PMI__L"
            ],

            growth_z[
                "ISM_Services_PMI__L"
            ],

            -growth_z[
                "Initial_Claims_4W_MA__L"
            ],

            -growth_z[
                "Unemployment_Rate__L"
            ],
        ],
        axis=1,
    ).mean(
        axis=1,
        skipna=True,
    )

    growth_momentum = pd.concat(
        [
            growth_z[
                "GDP_Real_YoY__M"
            ],

            growth_z[
                "ISM_Manufacturing_PMI__M"
            ],

            growth_z[
                "ISM_Services_PMI__M"
            ],

            -growth_z[
                "Initial_Claims_4W_MA__M"
            ],

            -growth_z[
                "Unemployment_Rate__M"
            ],
        ],
        axis=1,
    ).mean(
        axis=1,
        skipna=True,
    )

    growth_scores = pd.DataFrame(
        index=features.index
    )

    growth_scores[
        "Growth_Level"
    ] = growth_level

    growth_scores[
        "Growth_Momentum"
    ] = growth_momentum

    growth_scores[
        "Growth_State"
    ] = (
        growth_scores[
            [
                "Growth_Level",
                "Growth_Momentum",
            ]
        ]
        .mean(axis=1)
    )

    # -----------------------------------------------------------------
    # Inflation
    # -----------------------------------------------------------------

    inflation_input = (
        features[
            inflation_core
        ]
        .copy()
    )

    (
        inflation_z,
        inflation_mean,
        inflation_std,
    ) = fixed_calibration_zscore(
        inflation_input,
        TRAIN_END,
    )

    inflation_level = pd.concat(
        [
            inflation_z[
                "CPI_Core_YoY__L"
            ],

            inflation_z[
                "PCE_Core_YoY__L"
            ],

            inflation_z[
                "US_5Y5Y_Forward_Inflation__L"
            ],
        ],
        axis=1,
    ).mean(
        axis=1,
        skipna=True,
    )

    inflation_momentum = pd.concat(
        [
            inflation_z[
                "CPI_Core_YoY__M"
            ],

            inflation_z[
                "CPI_Headline_YoY__M"
            ],

            inflation_z[
                "PCE_Core_YoY__M"
            ],

            inflation_z[
                "PCE_Headline_YoY__M"
            ],

            inflation_z[
                "US_5Y5Y_Forward_Inflation__M"
            ],
        ],
        axis=1,
    ).mean(
        axis=1,
        skipna=True,
    )

    inflation_scores = pd.DataFrame(
        index=features.index
    )

    inflation_scores[
        "Inflation_Level"
    ] = inflation_level

    inflation_scores[
        "Inflation_Momentum"
    ] = inflation_momentum

    inflation_scores[
        "Inflation_State"
    ] = (
        inflation_scores[
            [
                "Inflation_Level",
                "Inflation_Momentum",
            ]
        ]
        .mean(axis=1)
    )

    # -----------------------------------------------------------------
    # Financial conditions
    # -----------------------------------------------------------------

    financial_score_input = pd.DataFrame(
        index=features.index
    )

    financial_score_input[
        "Yield_Level_Factor"
    ] = (
        yield_macro_factors[
            "Yield_Level_Factor"
        ]
    )

    financial_score_input[
        "Yield_Parallel_Momentum"
    ] = (
        yield_macro_factors[
            "Yield_Parallel_Momentum"
        ]
    )

    financial_score_input[
        "Real_Yield_Level"
    ] = (
        features[
            "US_10Y_TIPS_Real_Yield__L"
        ]
    )

    financial_score_input[
        "Real_Yield_Momentum"
    ] = (
        features[
            "US_10Y_TIPS_Real_Yield__M"
        ]
    )

    financial_score_input[
        "Fed_Level"
    ] = (
        features[
            "Fed_Funds_Rate__L"
        ]
    )

    financial_score_input[
        "Fed_Momentum"
    ] = (
        features[
            "Fed_Funds_Rate__M"
        ]
    )

    financial_score_input[
        "VIX_Level"
    ] = (
        features[
            "VIX__L"
        ]
    )

    financial_score_input[
        "VIX_Momentum"
    ] = (
        features[
            "VIX__M"
        ]
    )

    financial_score_input[
        "MOVE_Level"
    ] = (
        features[
            "MOVE__L"
        ]
    )

    financial_score_input[
        "MOVE_Momentum"
    ] = (
        features[
            "MOVE__M"
        ]
    )

    financial_score_input[
        "DXY_Level"
    ] = (
        features[
            "DXY__L"
        ]
    )

    financial_score_input[
        "DXY_Momentum"
    ] = (
        features[
            "DXY__M"
        ]
    )

    (
        financial_z,
        financial_mean,
        financial_std,
    ) = fixed_calibration_zscore(
        financial_score_input,
        TRAIN_END,
    )

    financial_subscores = pd.DataFrame(
        index=features.index
    )

    financial_subscores[
        "Rates_Level"
    ] = (
        financial_z[
            [
                "Yield_Level_Factor",
                "Real_Yield_Level",
                "Fed_Level",
            ]
        ]
        .mean(axis=1)
    )

    financial_subscores[
        "Stress_Level"
    ] = (
        financial_z[
            [
                "VIX_Level",
                "MOVE_Level",
            ]
        ]
        .mean(axis=1)
    )

    financial_subscores[
        "Dollar_Level"
    ] = (
        financial_z[
            "DXY_Level"
        ]
    )

    financial_level = (
        financial_subscores[
            [
                "Rates_Level",
                "Stress_Level",
                "Dollar_Level",
            ]
        ]
        .mean(axis=1)
    )

    financial_subscores[
        "Rates_Momentum"
    ] = (
        financial_z[
            [
                "Yield_Parallel_Momentum",
                "Real_Yield_Momentum",
                "Fed_Momentum",
            ]
        ]
        .mean(axis=1)
    )

    financial_subscores[
        "Stress_Momentum"
    ] = (
        financial_z[
            [
                "VIX_Momentum",
                "MOVE_Momentum",
            ]
        ]
        .mean(axis=1)
    )

    financial_subscores[
        "Dollar_Momentum"
    ] = (
        financial_z[
            "DXY_Momentum"
        ]
    )

    financial_momentum = (
        financial_subscores[
            [
                "Rates_Momentum",
                "Stress_Momentum",
                "Dollar_Momentum",
            ]
        ]
        .mean(axis=1)
    )

    financial_scores = pd.DataFrame(
        index=features.index
    )

    financial_scores[
        "Financial_Tightness_Level"
    ] = financial_level

    financial_scores[
        "Financial_Tightness_Momentum"
    ] = financial_momentum

    financial_scores[
        "Financial_Tightness_State"
    ] = (
        financial_scores[
            [
                "Financial_Tightness_Level",
                "Financial_Tightness_Momentum",
            ]
        ]
        .mean(axis=1)
    )

    # -----------------------------------------------------------------
    # Curve diagnostics
    # -----------------------------------------------------------------

    curve_diagnostics = pd.DataFrame(
        index=features.index
    )

    curve_diagnostics[
        "Yield_Slope_Factor"
    ] = (
        yield_macro_factors[
            "Yield_Slope_Factor"
        ]
    )

    curve_diagnostics[
        "Yield_Steepening_Momentum"
    ] = (
        yield_macro_factors[
            "Yield_Steepening_Momentum"
        ]
    )

    curve_diagnostics[
        "2s10s_Level"
    ] = (
        features[
            "US_2Y10Y_Spread__L"
        ]
    )

    curve_diagnostics[
        "2s10s_Momentum"
    ] = (
        features[
            "US_2Y10Y_Spread__M"
        ]
    )

    macro_state = pd.concat(
        [
            growth_scores,
            inflation_scores,
            financial_scores,
            curve_diagnostics,
        ],
        axis=1,
    )

    return {
        "macro_state":
            macro_state,

        "growth_scores":
            growth_scores,

        "inflation_scores":
            inflation_scores,

        "financial_scores":
            financial_scores,

        "growth_core":
            growth_core,

        "inflation_core":
            inflation_core,
    }


# =============================================================================
# BLOCK PCA
# =============================================================================

def fit_block_pca(
    block_df,
    train_end,
    variance_target=0.80,
    min_components=2,
    max_components=4,
):
    train = (
        block_df.loc[
            block_df.index
            <= train_end
        ]
        .dropna()
        .copy()
    )

    if len(train) < 24:
        raise RuntimeError(
            "Too few complete training observations."
        )

    scaler = StandardScaler()

    train_scaled = (
        scaler.fit_transform(
            train
        )
    )

    full_pca = PCA()

    full_pca.fit(
        train_scaled
    )

    cumulative = (
        full_pca
        .explained_variance_ratio_
        .cumsum()
    )

    n_components = (
        np.searchsorted(
            cumulative,
            variance_target,
        )
        + 1
    )

    n_components = max(
        min_components,
        n_components,
    )

    n_components = min(
        max_components,
        n_components,
        block_df.shape[1],
    )

    pca = PCA(
        n_components=n_components
    )

    pca.fit(
        train_scaled
    )

    valid = (
        block_df
        .notna()
        .all(axis=1)
    )

    scaled_all = (
        scaler.transform(
            block_df.loc[
                valid
            ]
        )
    )

    scores_array = (
        pca.transform(
            scaled_all
        )
    )

    pc_names = [
        f"PC{i}"
        for i in range(
            1,
            n_components + 1,
        )
    ]

    scores = pd.DataFrame(
        np.nan,
        index=block_df.index,
        columns=pc_names,
    )

    scores.loc[
        valid,
        pc_names,
    ] = scores_array

    return {
        "scores":
            scores,

        "scaler":
            scaler,

        "pca":
            pca,

        "n_components":
            n_components,

        "variance":
            pca.explained_variance_ratio_,
    }


def normalize_pca_block(
    score_df,
    train_end,
):
    train = (
        score_df.loc[
            score_df.index
            <= train_end
        ]
    )

    mean = train.mean()

    std = train.std(
        ddof=0
    )

    z = (
        score_df - mean
    ) / std.replace(
        0,
        np.nan,
    )

    k = score_df.shape[1]

    return (
        z
        / np.sqrt(k)
    )


def build_statistical_state(
    features,
    yield_macro_factors,
):
    growth_pca_inputs = [
        "GDP_Real_YoY__L",
        "GDP_Real_YoY__M",

        "ISM_Manufacturing_PMI__L",
        "ISM_Manufacturing_PMI__M",

        "ISM_Services_PMI__L",
        "ISM_Services_PMI__M",

        "Initial_Claims_4W_MA__L",
        "Initial_Claims_4W_MA__M",

        "Unemployment_Rate__L",
        "Unemployment_Rate__M",
    ]

    inflation_pca_inputs = [
        "CPI_Core_YoY__L",
        "CPI_Core_YoY__M",

        "CPI_Headline_YoY__M",

        "PCE_Core_YoY__L",
        "PCE_Core_YoY__M",

        "PCE_Headline_YoY__M",

        "US_5Y5Y_Forward_Inflation__L",
        "US_5Y5Y_Forward_Inflation__M",
    ]

    financial_pca_input = pd.DataFrame(
        index=features.index
    )

    for col in [
        "Yield_Level_Factor",
        "Yield_Slope_Factor",
        "Yield_Curvature_Factor",

        "Yield_Parallel_Momentum",
        "Yield_Steepening_Momentum",
        "Yield_Curvature_Momentum",
    ]:
        financial_pca_input[col] = (
            yield_macro_factors[col]
        )

    financial_pca_input[
        "Real_Yield_Level"
    ] = (
        features[
            "US_10Y_TIPS_Real_Yield__L"
        ]
    )

    financial_pca_input[
        "Real_Yield_Momentum"
    ] = (
        features[
            "US_10Y_TIPS_Real_Yield__M"
        ]
    )

    financial_pca_input[
        "Fed_Level"
    ] = (
        features[
            "Fed_Funds_Rate__L"
        ]
    )

    financial_pca_input[
        "Fed_Momentum"
    ] = (
        features[
            "Fed_Funds_Rate__M"
        ]
    )

    financial_pca_input[
        "VIX_Level"
    ] = (
        features[
            "VIX__L"
        ]
    )

    financial_pca_input[
        "VIX_Momentum"
    ] = (
        features[
            "VIX__M"
        ]
    )

    financial_pca_input[
        "MOVE_Level"
    ] = (
        features[
            "MOVE__L"
        ]
    )

    financial_pca_input[
        "MOVE_Momentum"
    ] = (
        features[
            "MOVE__M"
        ]
    )

    financial_pca_input[
        "DXY_Level"
    ] = (
        features[
            "DXY__L"
        ]
    )

    financial_pca_input[
        "DXY_Momentum"
    ] = (
        features[
            "DXY__M"
        ]
    )

    growth_result = fit_block_pca(
        features[
            growth_pca_inputs
        ].copy(),
        TRAIN_END,
    )

    inflation_result = fit_block_pca(
        features[
            inflation_pca_inputs
        ].copy(),
        TRAIN_END,
    )

    financial_result = fit_block_pca(
        financial_pca_input,
        TRAIN_END,
    )

    growth_stat = (
        normalize_pca_block(
            growth_result[
                "scores"
            ],
            TRAIN_END,
        )
    )

    inflation_stat = (
        normalize_pca_block(
            inflation_result[
                "scores"
            ],
            TRAIN_END,
        )
    )

    financial_stat = (
        normalize_pca_block(
            financial_result[
                "scores"
            ],
            TRAIN_END,
        )
    )

    growth_stat.columns = [
        f"Growth_{col}"
        for col
        in growth_stat.columns
    ]

    inflation_stat.columns = [
        f"Inflation_{col}"
        for col
        in inflation_stat.columns
    ]

    financial_stat.columns = [
        f"Financial_{col}"
        for col
        in financial_stat.columns
    ]

    statistical_state = pd.concat(
        [
            growth_stat,
            inflation_stat,
            financial_stat,
        ],
        axis=1,
    )

    return {
        "statistical_state":
            statistical_state,

        "growth_result":
            growth_result,

        "inflation_result":
            inflation_result,

        "financial_result":
            financial_result,
    }


# =============================================================================
# FINAL KMEANS
# =============================================================================

def build_kmeans(
    statistical_state,
):
    cluster_train = (
        statistical_state.loc[
            statistical_state.index
            <= TRAIN_END
        ]
        .dropna()
        .copy()
    )

    cluster_2026 = (
        statistical_state.loc[
            statistical_state.index.year
            == TARGET_YEAR
        ]
        .dropna()
        .copy()
    )

    print()
    print("=" * 90)
    print("CALIBRATION SAMPLE")
    print("=" * 90)

    print(
        "Training:",
        cluster_train.shape,
    )

    print(
        "Training period:",
        cluster_train.index.min(),
        "→",
        cluster_train.index.max(),
    )

    print(
        "2026:",
        cluster_2026.shape,
    )

    print(
        "2026 period:",
        cluster_2026.index.min(),
        "→",
        cluster_2026.index.max(),
    )

    if len(cluster_train) != 194:
        raise RuntimeError(
            "Expected 194 training observations; "
            f"got {len(cluster_train)}"
        )

    if len(cluster_2026) != 9:
        raise RuntimeError(
            "Expected 9 target-year observations; "
            f"got {len(cluster_2026)}"
        )

    if cluster_train.shape[1] != 11:
        raise RuntimeError(
            "Expected 11-dimensional statistical state; "
            f"got {cluster_train.shape[1]}"
        )

    model = KMeans(
        n_clusters=FINAL_K,
        random_state=42,
        n_init=50,
    )

    model.fit(
        cluster_train
    )

    oos_cluster = (
        model.predict(
            cluster_2026
        )
    )

    oos = pd.DataFrame(
        index=cluster_2026.index
    )

    oos[
        "Cluster"
    ] = oos_cluster

    oos[
        "KMeans_Macro_Regime"
    ] = (
        oos[
            "Cluster"
        ]
        .map(
            CLUSTER_LABELS
        )
    )

    distances = (
        model.transform(
            cluster_2026
        )
    )

    sorted_distances = np.sort(
        distances,
        axis=1,
    )

    nearest = (
        sorted_distances[:, 0]
    )

    second_nearest = (
        sorted_distances[:, 1]
    )

    cluster_margin = (
        second_nearest
        - nearest
    ) / (
        second_nearest
        + 1e-9
    )

    oos[
        "Cluster_Distance"
    ] = nearest

    oos[
        "KMeans_Confidence"
    ] = cluster_margin

    return (
        oos,
        model,
        cluster_train,
        cluster_2026,
    )


# =============================================================================
# ECONOMIC ENGINE / FINAL REGIME
# =============================================================================

def sigmoid(x):
    x = np.clip(
        x,
        -10,
        10,
    )

    return (
        1
        / (
            1
            + np.exp(-x)
        )
    )


def classify_risk_overlay(
    financial,
    market,
    band=0.20,
):
    if (
        financial > band
        and market < -band
    ):
        return "Risk_Off"

    if (
        financial < -band
        and market > band
    ):
        return "Risk_On"

    return "Mixed_Neutral"


def build_final_regime(
    features,
    market_confirmation,
    macro_state,
    oos_kmeans,
):
    econ_2026 = (
        macro_state.loc[
            macro_state.index.year
            == TARGET_YEAR
        ]
        .copy()
    )

    econ_2026[
        "Reflation_Score"
    ] = (
        sigmoid(
            econ_2026[
                "Growth_Momentum"
            ]
        )
        + sigmoid(
            econ_2026[
                "Inflation_Momentum"
            ]
        )
        + sigmoid(
            -econ_2026[
                "Financial_Tightness_State"
            ]
        )
    ) / 3

    econ_2026[
        "Overheating_Score"
    ] = (
        sigmoid(
            econ_2026[
                "Growth_Level"
            ]
        )
        + sigmoid(
            econ_2026[
                "Growth_Momentum"
            ]
        )
        + sigmoid(
            econ_2026[
                "Inflation_Level"
            ]
        )
        + sigmoid(
            econ_2026[
                "Inflation_Momentum"
            ]
        )
    ) / 4

    econ_2026[
        "Stagflation_Score"
    ] = (
        sigmoid(
            -econ_2026[
                "Growth_State"
            ]
        )
        + sigmoid(
            econ_2026[
                "Inflation_Level"
            ]
        )
        + sigmoid(
            econ_2026[
                "Financial_Tightness_State"
            ]
        )
    ) / 3

    econ_2026[
        "Disinflation_Score"
    ] = (
        sigmoid(
            -econ_2026[
                "Growth_Momentum"
            ]
        )
        + sigmoid(
            -econ_2026[
                "Inflation_Level"
            ]
        )
        + sigmoid(
            -econ_2026[
                "Inflation_Momentum"
            ]
        )
    ) / 3

    economic_score_cols = [
        "Reflation_Score",
        "Overheating_Score",
        "Stagflation_Score",
        "Disinflation_Score",
    ]

    economic_regime_map = {
        "Reflation_Score":
            "Reflation_Recovery",

        "Overheating_Score":
            "Overheating_Late_Expansion",

        "Stagflation_Score":
            "High_Inflation_Slowdown",

        "Disinflation_Score":
            "Disinflationary_Slowdown",
    }

    econ_2026[
        "Economic_Engine_Regime"
    ] = (
        econ_2026[
            economic_score_cols
        ]
        .idxmax(axis=1)
        .map(
            economic_regime_map
        )
    )

    economic_sorted = np.sort(
        econ_2026[
            economic_score_cols
        ].values,
        axis=1,
    )

    econ_2026[
        "Economic_Confidence"
    ] = (
        economic_sorted[:, -1]
        - economic_sorted[:, -2]
    )

    # -----------------------------------------------------------------
    # Market confirmation
    # -----------------------------------------------------------------

    market_train = (
        market_confirmation.loc[
            market_confirmation.index
            <= TRAIN_END
        ]
    )

    market_mean = (
        market_train.mean()
    )

    market_std = (
        market_train
        .std(ddof=0)
        .replace(
            0,
            np.nan,
        )
    )

    market_z = (
        market_confirmation
        - market_mean
    ) / market_std

    market_risk_score = (
        market_z[
            "Nasdaq100_Futures__M"
        ]
        + market_z[
            "Copper_Futures__M"
        ]
    ) / 2

    risk_overlay_2026 = pd.DataFrame(
        index=econ_2026.index
    )

    risk_overlay_2026[
        "Financial_Tightness"
    ] = (
        econ_2026[
            "Financial_Tightness_State"
        ]
    )

    risk_overlay_2026[
        "Market_Risk_Score"
    ] = (
        market_risk_score
    )

    risk_overlay_2026[
        "Risk_Overlay"
    ] = [
        classify_risk_overlay(
            row[
                "Financial_Tightness"
            ],
            row[
                "Market_Risk_Score"
            ],
        )
        for _, row
        in risk_overlay_2026.iterrows()
    ]

    commodity_confirmation = pd.DataFrame(
        index=features.index
    )

    commodity_confirmation[
        "Gold_Momentum_Z"
    ] = (
        market_z[
            "Gold_Futures__M"
        ]
    )

    commodity_confirmation[
        "Copper_Momentum_Z"
    ] = (
        market_z[
            "Copper_Futures__M"
        ]
    )

    commodity_confirmation[
        "Natural_Gas_Momentum_Z"
    ] = (
        market_z[
            "Natural_Gas_Futures__M"
        ]
    )

    commodity_confirmation[
        "Wheat_Momentum_Z"
    ] = (
        market_z[
            "Wheat_Futures__M"
        ]
    )

    regime_2026 = pd.concat(
        [
            oos_kmeans,

            econ_2026[
                economic_score_cols
                + [
                    "Economic_Engine_Regime",
                    "Economic_Confidence",
                ]
            ],

            risk_overlay_2026[
                [
                    "Risk_Overlay",
                    "Market_Risk_Score",
                ]
            ],

            commodity_confirmation[
                [
                    "Gold_Momentum_Z",
                    "Copper_Momentum_Z",
                    "Natural_Gas_Momentum_Z",
                    "Wheat_Momentum_Z",
                ]
            ],
        ],
        axis=1,
        join="inner",
    )

    regime_2026[
        "Engine_Agreement"
    ] = (
        regime_2026[
            "KMeans_Macro_Regime"
        ]
        == regime_2026[
            "Economic_Engine_Regime"
        ]
    )

    def final_regime_rule(row):
        if row[
            "Engine_Agreement"
        ]:
            return row[
                "KMeans_Macro_Regime"
            ]

        return (
            "Transition: "
            + row[
                "KMeans_Macro_Regime"
            ]
            + " ↔ "
            + row[
                "Economic_Engine_Regime"
            ]
        )

    regime_2026[
        "Final_Regime"
    ] = (
        regime_2026.apply(
            final_regime_rule,
            axis=1,
        )
    )

    regime_2026[
        "Final_Confidence"
    ] = (
        0.5
        * regime_2026[
            "KMeans_Confidence"
        ]
        + 0.5
        * regime_2026[
            "Economic_Confidence"
        ]
    )

    regime_2026.loc[
        ~regime_2026[
            "Engine_Agreement"
        ],
        "Final_Confidence",
    ] *= 0.70

    regime_2026[
        "Data_Status"
    ] = "Completed_Month"

    latest_date = (
        regime_2026.index.max()
    )

    regime_2026.loc[
        latest_date,
        "Data_Status",
    ] = "Partial_Month_Snapshot"

    return (
        regime_2026,
        econ_2026,
    )


# =============================================================================
# VALIDATION
# =============================================================================

def validate_expected_snapshot(
    regime_2026,
    macro_state,
):
    print()
    print("=" * 90)
    print("FROZEN FINAL SNAPSHOT VERIFICATION")
    print("=" * 90)

    if len(regime_2026) != 9:
        raise RuntimeError(
            f"Expected 9 rows; got {len(regime_2026)}"
        )

    expected_dates = pd.to_datetime([
        "2026-01-30",
        "2026-02-27",
        "2026-03-31",
        "2026-04-30",
        "2026-05-29",
        "2026-06-30",
        "2026-07-31",
        "2026-08-31",
        "2026-09-23",
    ])

    if not regime_2026.index.equals(
        pd.DatetimeIndex(
            expected_dates,
            name=regime_2026.index.name,
        )
    ):
        raise RuntimeError(
            "2026 regime dates do not match "
            "the frozen snapshot."
        )

    latest = (
        regime_2026
        .loc[
            pd.Timestamp("2026-09-23")
        ]
    )

    expected_strings = {
        "KMeans_Macro_Regime":
            "High_Inflation_Slowdown",

        "Economic_Engine_Regime":
            "High_Inflation_Slowdown",

        "Risk_Overlay":
            "Mixed_Neutral",

        "Final_Regime":
            "High_Inflation_Slowdown",

        "Data_Status":
            "Partial_Month_Snapshot",
    }

    for col, expected in (
        expected_strings.items()
    ):
        actual = latest[col]

        status = (
            "PASS"
            if actual == expected
            else "FAIL"
        )

        print(
            f"{status:<5} "
            f"{col:<30} "
            f"{actual}"
        )

        if actual != expected:
            raise RuntimeError(
                f"{col}: expected={expected}, "
                f"actual={actual}"
            )

    if bool(
        latest[
            "Engine_Agreement"
        ]
    ) is not True:
        raise RuntimeError(
            "Latest Engine_Agreement must be True."
        )

    expected_numeric = {
        "KMeans_Confidence":
            0.331008,

        "Economic_Confidence":
            0.001390,

        "Final_Confidence":
            0.166199,

        "Stagflation_Score":
            0.541048,

        "Reflation_Score":
            0.457123,
    }

    for col, expected in (
        expected_numeric.items()
    ):
        actual = float(
            latest[col]
        )

        ok = np.isclose(
            actual,
            expected,
            rtol=0,
            atol=5e-6,
        )

        print(
            f"{'PASS' if ok else 'FAIL':<5} "
            f"{col:<30} "
            f"{actual:.9f}"
        )

        if not ok:
            raise RuntimeError(
                f"{col}: expected≈{expected}, "
                f"actual={actual}"
            )

    latest_macro = (
        macro_state.loc[
            pd.Timestamp("2026-09-23")
        ]
    )

    expected_macro = {
        "Growth_Momentum":
            0.287921,

        "Inflation_Momentum":
            -0.463535,

        "Growth_Level":
            0.345695,

        "Inflation_Level":
            0.470179,

        "Financial_Tightness_State":
            0.348544,
    }

    for col, expected in (
        expected_macro.items()
    ):
        actual = float(
            latest_macro[col]
        )

        ok = np.isclose(
            actual,
            expected,
            rtol=0,
            atol=5e-6,
        )

        print(
            f"{'PASS' if ok else 'FAIL':<5} "
            f"{col:<30} "
            f"{actual:.9f}"
        )

        if not ok:
            raise RuntimeError(
                f"{col}: expected≈{expected}, "
                f"actual={actual}"
            )

    print()
    print(
        "PASS: latest 2026-09-23 frozen "
        "regime snapshot matches."
    )


def compare_local_frozen_result(
    generated,
):
    if not LOCAL_FROZEN_RESULT_PATH.exists():
        print()
        print(
            "Local frozen final-result parquet "
            "not found; exact local comparison skipped."
        )
        return

    baseline = pd.read_parquet(
        LOCAL_FROZEN_RESULT_PATH
    )

    date_col = (
        "Date"
        if "Date" in baseline.columns
        else baseline.columns[0]
    )

    baseline[date_col] = pd.to_datetime(
        baseline[date_col],
        errors="coerce",
    )

    generated = (
        generated
        .reset_index()
    )

    generated_date_col = (
        generated.columns[0]
    )

    generated = generated.rename(
        columns={
            generated_date_col:
                "Date",
        }
    )

    baseline = baseline.rename(
        columns={
            date_col:
                "Date",
        }
    )

    baseline = (
        baseline
        .sort_values("Date")
        .reset_index(drop=True)
    )

    generated = (
        generated
        .sort_values("Date")
        .reset_index(drop=True)
    )

    print()
    print("=" * 90)
    print("FINAL 2026 EXACT LOCAL BASELINE COMPARISON")
    print("=" * 90)

    if len(baseline) != 9:
        raise RuntimeError(
            f"Baseline rows != 9: "
            f"{len(baseline)}"
        )

    if len(generated) != 9:
        raise RuntimeError(
            f"Generated rows != 9: "
            f"{len(generated)}"
        )

    if not baseline[
        "Date"
    ].equals(
        generated[
            "Date"
        ]
    ):
        raise RuntimeError(
            "Final regime date mismatch."
        )

    print("PASS  Dates 9/9")

    categorical_columns = [
        "Cluster",
        "KMeans_Macro_Regime",
        "Economic_Engine_Regime",
        "Risk_Overlay",
        "Engine_Agreement",
        "Final_Regime",
        "Data_Status",
    ]

    for col in categorical_columns:
        if col not in baseline.columns:
            continue

        if col not in generated.columns:
            raise RuntimeError(
                f"Generated final result "
                f"missing {col}"
            )

        same = (
            baseline[col]
            .astype(str)
            .equals(
                generated[col]
                .astype(str)
            )
        )

        print(
            f"{'PASS' if same else 'FAIL':<5} "
            f"{col}"
        )

        if not same:
            temp = pd.DataFrame({
                "Date":
                    baseline["Date"],

                "baseline":
                    baseline[col],

                "generated":
                    generated[col],
            })

            print(
                temp[
                    temp["baseline"]
                    .astype(str)
                    != temp["generated"]
                    .astype(str)
                ].to_string(
                    index=False
                )
            )

            raise RuntimeError(
                f"{col} mismatch."
            )

    common_numeric = [
        col
        for col in baseline.columns
        if (
            col in generated.columns
            and col != "Date"
            and pd.api.types.is_numeric_dtype(
                baseline[col]
            )
        )
    ]

    total_mismatches = 0
    overall_max_diff = 0.0

    for col in common_numeric:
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
            rtol=1e-9,
            atol=1e-9,
            equal_nan=True,
        )

        mismatches = int(
            (~close).sum()
        )

        valid = (
            np.isfinite(a)
            & np.isfinite(b)
        )

        max_diff = (
            float(
                np.max(
                    np.abs(
                        a[valid]
                        - b[valid]
                    )
                )
            )
            if valid.any()
            else 0.0
        )

        overall_max_diff = max(
            overall_max_diff,
            max_diff,
        )

        total_mismatches += (
            mismatches
        )

        if mismatches:
            print(
                f"FAIL  {col:<30} "
                f"mismatches={mismatches} "
                f"max_abs_diff="
                f"{max_diff:.3e}"
            )

    if total_mismatches:
        raise RuntimeError(
            f"Final numeric comparison failed: "
            f"{total_mismatches} mismatches."
        )

    print(
        "PASS  All common numeric columns "
        "match within tolerance."
    )

    print(
        "Maximum absolute difference:",
        f"{overall_max_diff:.3e}",
    )


# =============================================================================
# SAVE
# =============================================================================

def save_outputs(
    regime_2026,
    macro_state,
    statistical_state,
):
    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    (
        regime_2026
        .reset_index()
        .to_parquet(
            OUTPUT_DIR
            / "2026_monthly_macro_regime.parquet",
            index=False,
        )
    )

    (
        regime_2026
        .reset_index()
        .to_csv(
            OUTPUT_DIR
            / "2026_monthly_macro_regime.csv",
            index=False,
            encoding="utf-8-sig",
        )
    )

    (
        macro_state
        .reset_index()
        .to_parquet(
            OUTPUT_DIR
            / "macro_state_scores.parquet",
            index=False,
        )
    )

    (
        statistical_state
        .reset_index()
        .to_parquet(
            OUTPUT_DIR
            / "statistical_state_vector.parquet",
            index=False,
        )
    )


# =============================================================================
# MAIN
# =============================================================================

def main():
    print("=" * 90)
    print(
        "BUILD OFFLINE FINAL MACRO REGIME"
    )
    print("=" * 90)

    features, market_confirmation = (
        load_feature_data()
    )

    print()
    print(
        "Feature rows:",
        len(features),
    )

    print(
        "Feature columns:",
        len(features.columns),
    )

    print(
        "Period:",
        features.index.min(),
        "→",
        features.index.max(),
    )

    if (
        len(features) != 313
        or len(features.columns) != 93
    ):
        raise RuntimeError(
            "Feature library dimensions "
            "do not match frozen model."
        )

    # -----------------------------------------------------------------
    # Treasury
    # -----------------------------------------------------------------

    treasury = (
        build_treasury_factors(
            features
        )
    )

    yield_macro_factors = (
        treasury[
            "yield_macro_factors"
        ]
    )

    print()
    print("=" * 90)
    print("TREASURY PCA")
    print("=" * 90)

    print(
        "Level explained variance:",
        np.round(
            treasury[
                "level_variance"
            ],
            6,
        ),
    )

    print(
        "Momentum explained variance:",
        np.round(
            treasury[
                "momentum_variance"
            ],
            6,
        ),
    )

    # -----------------------------------------------------------------
    # Economic engine state
    # -----------------------------------------------------------------

    macro_result = (
        build_macro_state(
            features,
            yield_macro_factors,
        )
    )

    macro_state = (
        macro_result[
            "macro_state"
        ]
    )

    # -----------------------------------------------------------------
    # Statistical PCA state
    # -----------------------------------------------------------------

    stat_result = (
        build_statistical_state(
            features,
            yield_macro_factors,
        )
    )

    statistical_state = (
        stat_result[
            "statistical_state"
        ]
    )

    print()
    print("=" * 90)
    print("BLOCK PCA")
    print("=" * 90)

    print(
        "Growth PCA components:",
        stat_result[
            "growth_result"
        ][
            "n_components"
        ],
    )

    print(
        "Inflation PCA components:",
        stat_result[
            "inflation_result"
        ][
            "n_components"
        ],
    )

    print(
        "Financial PCA components:",
        stat_result[
            "financial_result"
        ][
            "n_components"
        ],
    )

    print(
        "Statistical-state dimensions:",
        statistical_state.shape[1],
    )

    # -----------------------------------------------------------------
    # KMeans
    # -----------------------------------------------------------------

    (
        oos_kmeans,
        final_kmeans,
        cluster_train,
        cluster_2026,
    ) = build_kmeans(
        statistical_state
    )

    # -----------------------------------------------------------------
    # Final engine combination
    # -----------------------------------------------------------------

    (
        regime_2026,
        econ_2026,
    ) = build_final_regime(
        features,
        market_confirmation,
        macro_state,
        oos_kmeans,
    )

    print()
    print("=" * 90)
    print("2026 FINAL REGIME")
    print("=" * 90)

    display_columns = [
        "Cluster",
        "KMeans_Macro_Regime",
        "Economic_Engine_Regime",
        "Risk_Overlay",
        "Engine_Agreement",
        "Final_Regime",
        "Final_Confidence",
        "Data_Status",
    ]

    print(
        regime_2026[
            display_columns
        ].to_string()
    )

    validate_expected_snapshot(
        regime_2026,
        macro_state,
    )

    compare_local_frozen_result(
        regime_2026
    )

    save_outputs(
        regime_2026,
        macro_state,
        statistical_state,
    )

    latest = (
        regime_2026
        .iloc[-1]
    )

    print()
    print("=" * 90)
    print("LATEST FROZEN REGIME")
    print("=" * 90)

    print(
        "Latest Date:",
        regime_2026.index[-1],
    )

    print(
        "KMeans:",
        latest[
            "KMeans_Macro_Regime"
        ],
    )

    print(
        "Economic Engine:",
        latest[
            "Economic_Engine_Regime"
        ],
    )

    print(
        "Final Regime:",
        latest[
            "Final_Regime"
        ],
    )

    print(
        "Risk Overlay:",
        latest[
            "Risk_Overlay"
        ],
    )

    print(
        "Final Confidence:",
        f"{latest['Final_Confidence']:.9f}",
    )

    print(
        "Status:",
        latest[
            "Data_Status"
        ],
    )

    print()
    print("Output:")
    print(OUTPUT_DIR)

    print()
    print(
        "PASS: frozen final macro regime "
        "reproduced offline."
    )


if __name__ == "__main__":
    main()