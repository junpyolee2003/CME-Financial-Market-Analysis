"""Deterministic, release-aware Part 6A research matrices.

Only reconstructible repository sources are materialized. Registry membership is
not sufficient: each emitted feature must have observations and an availability
rule that can be enforced by a backward as-of join.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .availability import apply_availability_policy, policy_for_series, validate_policy_assignment
from .pit import backward_asof_join, expanding_prior_zscore
from .registry import load_feature_registry
from .targets import build_research_targets

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ("NQ", "GC", "SI", "CL", "NG")
SYMBOLS = {asset: f"{asset}_F" for asset in ASSETS}
RESEARCH_END = pd.Timestamp("2025-12-31", tz="UTC")

FRED_FEATURES = {
    "NQ_DGS2": "DGS2", "NQ_DGS5": "DGS5", "NQ_DGS10": "DGS10",
    "NQ_DFII10": "DFII10", "NQ_T10Y2Y": "T10Y2Y", "NQ_T10YIE": "T10YIE",
    "NQ_HY_OAS": "BAMLH0A0HYM2", "NQ_VIX": "VIXCLS",
    "GC_REAL_YIELD": "DFII10", "GC_INFLATION_EXPECTATIONS": "T10YIE",
    "GC_FED_RATES": "DFF", "SI_REAL_YIELD": "DFII10",
}
ALFRED_FEATURES = {"GC_INFLATION": "CPIAUCSL", "SI_GROWTH": "GDPC1", "CL_GROWTH": "GDPC1"}
AUX_LEVEL_FEATURES = {"NQ_DXY": "DX-Y.NYB", "GC_DXY": "DX-Y.NYB", "SI_DXY": "DX-Y.NYB", "CL_DXY": "DX-Y.NYB"}
CFTC_FILES = {
    "NQ_CFTC": "data/raw/cftc/tff/NQ_209742.csv",
    "GC_CFTC": "data/raw/cftc/legacy/GC_088691.csv",
    "SI_CFTC": "data/raw/cftc/legacy/SI_084691.csv",
    "CL_CFTC": "data/raw/cftc/legacy/CL_067651.csv",
    "NG_CFTC": "data/raw/cftc/legacy/NG_023651.csv",
}
EIA_WEEKLY_FEATURES = {
    "CL_COMMERCIAL_CRUDE": "PET.WCESTUS1.W", "CL_CUSHING": "PET.W_EPC0_SAX_YCUOK_MBBL.W",
    "CL_GASOLINE": "PET.WGTSTUS1.W", "CL_DISTILLATE": "PET.WDISTUS1.W",
    "CL_SPR": "PET.WCSSTUS1.W", "CL_PRODUCTION": "PET.WCRFPUS2.W",
    "CL_REFINERY_UTILIZATION": "PET.WPULEUS3.W", "NG_STORAGE": "NG.NW2_EPG0_SWO_R48_BCF.W",
}
REGIME_FEATURES = {"NQ_FROZEN_REGIME", "GC_FROZEN_REGIME"}
TECHNICAL_FEATURES = {f"{asset}_TECHNICAL" for asset in ASSETS}
SEASONAL_FEATURES = {"SI_SEASONALITY", "NG_SEASONALITY"}


@dataclass(frozen=True)
class FeatureLineage:
    feature_id: str
    matrix_column: str
    asset: str
    source: str
    source_role: str
    transform: str
    series_id: str
    availability_policy: str
    available_at_rule: str
    PIT_status: str
    model_eligibility: str
    historical_start: str
    historical_end: str
    non_null_rows: int
    development_non_null_rows: int
    OOS_feature_rows: int
    missing_rate: float
    limitations: str


def load_auxiliary_prices(asset: str) -> pd.DataFrame:
    return pd.read_csv(ROOT / f"data/raw/yfinance/{SYMBOLS[asset]}_continuous_aux.csv", encoding="utf-8-sig")


def _price_series(symbol: str, *, transform: str = "level") -> pd.DataFrame:
    frame = pd.read_csv(ROOT / f"data/raw/yfinance/{symbol}_continuous_aux.csv", encoding="utf-8-sig", usecols=["date", "Close"])
    frame["reference_date"] = pd.to_datetime(frame.pop("date"), utc=True)
    values = pd.to_numeric(frame.pop("Close"), errors="coerce")
    if transform == "return_20d":
        values = values.pct_change(20, fill_method=None)
    frame["value"] = values
    frame["available_at"] = apply_availability_policy(frame["reference_date"], policy_for_series("AUXILIARY_MARKET_CLOSE"))
    return frame.dropna(subset=["reference_date", "value"])


def _fred_series(series_id: str) -> pd.DataFrame:
    frame = pd.read_csv(ROOT / f"data/raw/fred/{series_id}.csv", encoding="utf-8-sig")
    frame["reference_date"] = pd.to_datetime(frame.pop("date"), utc=True)
    frame["available_at"] = apply_availability_policy(frame["reference_date"], policy_for_series(series_id))
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    return frame[["reference_date", "available_at", "value"]].dropna()


def _alfred_first_release(series_id: str) -> pd.DataFrame:
    calendar = pd.read_csv(ROOT / "data/raw/alfred/release_calendar.csv", encoding="utf-8-sig")
    frame = calendar.loc[calendar["series_id"].eq(series_id) & calendar["is_true_first_release"].eq(True)].copy()
    frame["reference_date"] = pd.to_datetime(frame["date"], utc=True)
    frame["available_at"] = apply_availability_policy(
        frame["reference_date"], policy_for_series("ALFRED_FIRST_RELEASE"),
        explicit_available_at=frame["first_release_date"],
    )
    frame["value"] = pd.to_numeric(frame["first_release_value"], errors="coerce")
    return frame[["reference_date", "available_at", "value"]].dropna()


def _cftc_series(relative_path: str) -> pd.DataFrame:
    frame = pd.read_csv(ROOT / relative_path, encoding="utf-8-sig", low_memory=False)
    if "Asset_Mgr_Positions_Long_All" in frame:
        long_col, short_col = "Asset_Mgr_Positions_Long_All", "Asset_Mgr_Positions_Short_All"
        report_col, oi_col = "Report_Date_as_YYYY-MM-DD", "Open_Interest_All"
    else:
        long_col, short_col = "Noncommercial Positions-Long (All)", "Noncommercial Positions-Short (All)"
        report_col, oi_col = "As of Date in Form YYYY-MM-DD", "Open Interest (All)"
    open_interest = pd.to_numeric(frame[oi_col], errors="coerce")
    net = pd.to_numeric(frame[long_col], errors="coerce") - pd.to_numeric(frame[short_col], errors="coerce")
    reference = pd.to_datetime(frame[report_col], utc=True, format="mixed")
    result = pd.DataFrame({
        "reference_date": reference,
        "available_at": apply_availability_policy(reference, policy_for_series("CFTC_RELEASE"), explicit_available_at=frame["release_date"]),
        "value": net.div(open_interest.replace(0, np.nan)),
    })
    return result.dropna().sort_values("available_at").drop_duplicates("available_at", keep="last")


def _eia_weekly_series(series_id: str) -> pd.DataFrame:
    frame = pd.read_csv(ROOT / f"data/raw/eia/{series_id}.csv", encoding="utf-8-sig", usecols=["date", "value"])
    frame["reference_date"] = pd.to_datetime(frame.pop("date"), utc=True)
    # Tracked EIA files lack record-level publication timestamps. Seven days is
    # a conservative lag for weekly releases (normally 5–6 days) and prevents
    # reference-period backdating, including common holiday shifts.
    frame["available_at"] = apply_availability_policy(frame["reference_date"], policy_for_series("EIA_WEEKLY_RELEASE"))
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    return frame[["reference_date", "available_at", "value"]].dropna()


def _regime_series() -> pd.DataFrame:
    frame = pd.read_csv(ROOT / "analysis/snapshots/frozen_monthly_regimes_2009_2025.csv", encoding="utf-8-sig")
    frame["reference_date"] = pd.to_datetime(frame["date"], utc=True)
    frame["available_at"] = apply_availability_policy(frame["reference_date"], policy_for_series("FROZEN_REGIME"))
    frame["value"] = frame["regime"]
    return frame[["reference_date", "available_at", "value"]].dropna()


def _curve_series(front: str, second: str) -> pd.DataFrame:
    first = pd.read_csv(ROOT / f"data/raw/eia/{front}.csv", encoding="utf-8-sig", usecols=["date", "value"]).rename(columns={"value": "front"})
    second_frame = pd.read_csv(ROOT / f"data/raw/eia/{second}.csv", encoding="utf-8-sig", usecols=["date", "value"]).rename(columns={"value": "second"})
    frame = first.merge(second_frame, on="date", how="inner")
    frame["reference_date"] = pd.to_datetime(frame["date"], utc=True)
    frame["available_at"] = apply_availability_policy(frame["reference_date"], policy_for_series("AUXILIARY_MARKET_CLOSE"))
    frame["value"] = pd.to_numeric(frame["second"], errors="coerce") - pd.to_numeric(frame["front"], errors="coerce")
    return frame[["reference_date", "available_at", "value"]].dropna()


def _join_feature(matrix: pd.DataFrame, releases: pd.DataFrame, column: str) -> pd.DataFrame:
    right = releases[["reference_date", "available_at", "value"]].dropna(subset=["available_at"]).copy()
    right = right.sort_values("available_at").drop_duplicates("available_at", keep="last")
    joined = backward_asof_join(matrix, right, observation_time="observation_time", available_at="available_at")
    return joined.rename(columns={"value": column, "reference_date": f"{column}__reference_date", "available_at": f"{column}__available_at"})


def _record_lineage(feature_id: str, column: str, matrix: pd.DataFrame, source: str, transform: str, series_id: str, availability_policy: str) -> FeatureLineage:
    registry = {row.feature_id: row for row in load_feature_registry()}[feature_id]
    values = matrix[column]
    observations = pd.to_datetime(matrix["observation_time"], utc=True)
    non_null = values.notna()
    dates = observations[non_null]
    development = observations.le(RESEARCH_END)
    return FeatureLineage(
        feature_id=feature_id, matrix_column=column, asset=registry.asset, source=source,
        source_role=registry.source_role, transform=transform, series_id=series_id,
        availability_policy=availability_policy, available_at_rule=registry.available_at_rule,
        PIT_status=registry.PIT_status, model_eligibility=registry.model_eligibility,
        historical_start=dates.min().date().isoformat() if len(dates) else "",
        historical_end=dates.max().date().isoformat() if len(dates) else "",
        non_null_rows=int(non_null.sum()), development_non_null_rows=int((non_null & development).sum()),
        OOS_feature_rows=int((non_null & ~development).sum()), missing_rate=float(1 - non_null.mean()),
        limitations=registry.limitations,
    )


def _materialize_ratio(matrix: pd.DataFrame) -> tuple[pd.DataFrame, list[tuple[str, str, str, str, str]]]:
    base = _join_feature(matrix, _price_series("GC_F"), "feature__si_gold_silver_ratio_raw")
    silver = pd.to_numeric(base["reference_price"], errors="coerce")
    ratio = pd.to_numeric(base["feature__si_gold_silver_ratio_raw"], errors="coerce").div(silver.replace(0, np.nan))
    base["feature__si_gold_silver_ratio_raw"] = ratio
    base["feature__si_gold_silver_ratio_change_5d"] = ratio.pct_change(5, fill_method=None)
    base["feature__si_gold_silver_ratio_prior_zscore"] = expanding_prior_zscore(ratio, min_periods=20)
    availability = base["feature__si_gold_silver_ratio_raw__available_at"]
    reference = base["feature__si_gold_silver_ratio_raw__reference_date"]
    for suffix in ("change_5d", "prior_zscore"):
        base[f"feature__si_gold_silver_ratio_{suffix}__available_at"] = availability
        base[f"feature__si_gold_silver_ratio_{suffix}__reference_date"] = reference
    market_policy = policy_for_series("AUXILIARY_MARKET_CLOSE")
    return base, [
        ("feature__si_gold_silver_ratio_raw", "data/raw/yfinance/GC_F_continuous_aux.csv|data/raw/yfinance/SI_F_continuous_aux.csv", "raw_ratio", "GC_F|SI_F", market_policy),
        ("feature__si_gold_silver_ratio_change_5d", "data/raw/yfinance/GC_F_continuous_aux.csv|data/raw/yfinance/SI_F_continuous_aux.csv", "historical_change_5d", "GC_F|SI_F", market_policy),
        ("feature__si_gold_silver_ratio_prior_zscore", "data/raw/yfinance/GC_F_continuous_aux.csv|data/raw/yfinance/SI_F_continuous_aux.csv", "expanding_prior_only_zscore", "GC_F|SI_F", market_policy),
    ]


def build_modeling_matrix(asset: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    if asset not in ASSETS:
        raise ValueError(f"unsupported asset: {asset}")
    matrix = build_research_targets(load_auxiliary_prices(asset))
    matrix.insert(0, "asset", asset)
    matrix["feature_cutoff_time"] = matrix["observation_time"]
    matrix["observation_time_semantics"] = "TRADING_SESSION_DATE_LABEL"
    matrix["feature_cutoff_semantics"] = "COMPLETED_SESSION_EOD"
    matrix["feature_lineage"] = "SEE_TRACKED_MATRIX_FEATURE_LINEAGE"
    matrix["PIT_flags"] = "RELEASE_AWARE_BACKWARD_ASOF;NO_FUTURE_BACKFILL"
    lineage_specs: list[tuple[str, str, str, str, str, str]] = []

    def add(feature_id: str, releases: pd.DataFrame, source: str, transform: str, series_id: str, policy_id: str, column: str | None = None):
        nonlocal matrix
        validate_policy_assignment(releases["reference_date"], releases["available_at"], policy_id)
        column = column or f"feature__{feature_id.lower()}"
        matrix = _join_feature(matrix, releases, column)
        lineage_specs.append((feature_id, column, source, transform, series_id, policy_id))

    for feature_id, series_id in FRED_FEATURES.items():
        if feature_id.startswith(asset + "_"):
            policy = policy_for_series(series_id)
            add(feature_id, _fred_series(series_id), f"data/raw/fred/{series_id}.csv", "level", series_id, policy)
    for feature_id, series_id in ALFRED_FEATURES.items():
        if feature_id.startswith(asset + "_"):
            add(feature_id, _alfred_first_release(series_id), "data/raw/alfred/release_calendar.csv", "first_release_value", series_id, policy_for_series("ALFRED_FIRST_RELEASE"))
    for feature_id, symbol in AUX_LEVEL_FEATURES.items():
        if feature_id.startswith(asset + "_"):
            add(feature_id, _price_series(symbol), f"data/raw/yfinance/{symbol}_continuous_aux.csv", "level", symbol, policy_for_series("AUXILIARY_MARKET_CLOSE"))
    for feature_id, relative_path in CFTC_FILES.items():
        if feature_id.startswith(asset + "_"):
            add(feature_id, _cftc_series(relative_path), relative_path, "net_position_share_of_open_interest", feature_id.split("_", 1)[0] + "_CFTC", policy_for_series("CFTC_RELEASE"))
    for feature_id, series_id in EIA_WEEKLY_FEATURES.items():
        if feature_id.startswith(asset + "_"):
            add(feature_id, _eia_weekly_series(series_id), f"data/raw/eia/{series_id}.csv", "level_conservative_reference_plus_7d", series_id, policy_for_series("EIA_WEEKLY_RELEASE"))
    for feature_id in REGIME_FEATURES:
        if feature_id.startswith(asset + "_"):
            add(feature_id, _regime_series(), "analysis/snapshots/frozen_monthly_regimes_2009_2025.csv", "frozen_label_next_federal_business_session", "FROZEN_REGIME", policy_for_series("FROZEN_REGIME"), "regime")

    technical_id = f"{asset}_TECHNICAL"
    add(technical_id, _price_series(SYMBOLS[asset], transform="return_20d"), f"data/raw/yfinance/{SYMBOLS[asset]}_continuous_aux.csv", "past_return_20d", SYMBOLS[asset], policy_for_series("AUXILIARY_MARKET_CLOSE"))
    seasonal_id = f"{asset}_SEASONALITY"
    if seasonal_id in SEASONAL_FEATURES:
        releases = pd.DataFrame({
            "reference_date": matrix["observation_time"],
            "value": np.sin(2 * np.pi * pd.to_datetime(matrix["observation_time"]).dt.dayofyear / 365.25),
        })
        calendar_policy = policy_for_series("DETERMINISTIC_CALENDAR")
        releases["available_at"] = apply_availability_policy(releases["reference_date"], calendar_policy)
        add(seasonal_id, releases, "deterministic_calendar", "day_of_year_sine_prior_known", "DETERMINISTIC_CALENDAR", calendar_policy)

    if asset == "NQ":
        add("NQ_CROSS_ASSET", _price_series("GC_F", transform="return_20d"), "data/raw/yfinance/GC_F_continuous_aux.csv", "gold_past_return_20d", "GC_F", policy_for_series("AUXILIARY_MARKET_CLOSE"))
    elif asset == "GC":
        add("GC_CROSS_ASSET", _price_series("NQ_F", transform="return_20d"), "data/raw/yfinance/NQ_F_continuous_aux.csv", "nq_past_return_20d", "NQ_F", policy_for_series("AUXILIARY_MARKET_CLOSE"))
    elif asset == "SI":
        add("SI_GOLD_LINKAGE", _price_series("GC_F", transform="return_20d"), "data/raw/yfinance/GC_F_continuous_aux.csv", "gold_past_return_20d", "GC_F", policy_for_series("AUXILIARY_MARKET_CLOSE"))
        add("SI_COPPER", _price_series("HG_F", transform="return_20d"), "data/raw/yfinance/HG_F_continuous_aux.csv", "copper_past_return_20d", "HG_F", policy_for_series("AUXILIARY_MARKET_CLOSE"))
        matrix, ratio_columns = _materialize_ratio(matrix)
        lineage_specs.extend(("SI_GOLD_SILVER_RATIO", column, source, transform, series_id, policy) for column, source, transform, series_id, policy in ratio_columns)
    elif asset == "CL":
        add("CL_CURVE", _curve_series("PET.RCLC1.D", "PET.RCLC2.D"), "data/raw/eia/PET.RCLC1.D.csv|data/raw/eia/PET.RCLC2.D.csv", "second_minus_front", "PET.RCLC1-2.D", policy_for_series("AUXILIARY_MARKET_CLOSE"))
    elif asset == "NG":
        add("NG_CURVE", _curve_series("NG.RNGC1.D", "NG.RNGC2.D"), "data/raw/eia/NG.RNGC1.D.csv|data/raw/eia/NG.RNGC2.D.csv", "second_minus_front", "NG.RNGC1-2.D", policy_for_series("AUXILIARY_MARKET_CLOSE"))

    lineage = pd.DataFrame([asdict(_record_lineage(feature_id, column, matrix, source, transform, series_id, policy)) for feature_id, column, source, transform, series_id, policy in lineage_specs])
    feature_columns = list(lineage["matrix_column"])
    ordered = [
        "asset", "observation_time", "observation_time_semantics", "feature_cutoff_time", "feature_cutoff_semantics", "target_reference_time", "regime",
        *[column for column in feature_columns if column != "regime"],
        *[column for column in matrix if column.endswith("__reference_date") or column.endswith("__available_at")],
        "feature_lineage", "PIT_flags", "target_5d", "target_10d", "target_20d",
        "target_ME0", "target_ME1", "target_ME2", "target_ME3", "research_or_oos",
        "valid_for_model_development", "target_source_role", "target_validity", "pnl_validity",
    ]
    ordered = list(dict.fromkeys(column for column in ordered if column in matrix))
    return matrix[ordered], lineage


def build_minimal_matrix(asset: str) -> pd.DataFrame:
    """Compatibility alias; Part 6A matrices now contain real features."""
    return build_modeling_matrix(asset)[0]


def executable_feature_ids(lineage: pd.DataFrame) -> set[str]:
    return set(lineage.loc[lineage["development_non_null_rows"].gt(0), "feature_id"])
