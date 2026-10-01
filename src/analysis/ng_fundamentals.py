"""Prompt 2 Natural Gas fundamentals, weather, positioning, and seasonality tools.

All historical explanatory panels retain their native release frequency.  The
module consumes Prompt 1's NG targets and frozen macro labels without refitting
or relabeling them.  Current forecasts and event risk are deliberately kept out
of historical relationship tests.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

import numpy as np
import pandas as pd
from scipy import stats


HISTORICAL_START = pd.Timestamp("2009-11-01")
HISTORICAL_END = pd.Timestamp("2025-12-31")
FORWARD_HORIZONS = (5, 10, 20)
MIN_INTERACTION_N = 20

REQUIRED_EVIDENCE_COLUMNS = {
    "block", "variable", "transformation", "frequency", "source",
    "start_date", "end_date", "n", "effect_5d", "effect_10d", "effect_20d",
    "spearman_5d", "spearman_10d", "spearman_20d", "q_5d", "q_10d", "q_20d",
    "bucket_monotonicity", "economic_materiality", "stability", "evidence_status",
    "interpretation", "limitations",
}

REQUIRED_SNAPSHOT_COLUMNS = {
    "block", "metric", "value", "unit", "observation_date", "collection_date",
    "source", "freshness", "status", "notes",
}


@dataclass(frozen=True)
class FundamentalSpec:
    block: str
    variable: str
    transformation: str
    panel: str
    column: str
    frequency: str
    source: str
    limitations: str
    buckets: int = 5


def benjamini_hochberg(values: pd.Series) -> pd.Series:
    """Deterministic Benjamini-Hochberg adjusted p-values."""

    numeric = pd.to_numeric(values, errors="coerce")
    valid = numeric.dropna().sort_values(kind="mergesort")
    output = pd.Series(np.nan, index=values.index, dtype=float)
    if valid.empty:
        return output
    m = len(valid)
    ranked = valid.to_numpy() * m / np.arange(1, m + 1)
    adjusted = np.minimum.accumulate(ranked[::-1])[::-1].clip(0.0, 1.0)
    output.loc[valid.index] = adjusted
    return output


def empirical_percentile(values: pd.Series, reference: pd.Series) -> pd.Series:
    """Map values to the fixed empirical CDF of a historical reference sample."""

    ref = np.sort(pd.to_numeric(reference, errors="coerce").dropna().to_numpy())
    numeric = pd.to_numeric(values, errors="coerce")
    if len(ref) == 0:
        return pd.Series(np.nan, index=values.index, dtype=float)
    result = np.searchsorted(ref, numeric.to_numpy(dtype=float), side="right") / len(ref)
    return pd.Series(result, index=values.index, dtype=float).where(numeric.notna())


def attach_targets(
    panel: pd.DataFrame,
    targets: pd.DataFrame,
    availability_column: str = "release_date",
    max_gap_days: int = 7,
) -> pd.DataFrame:
    """Attach one Prompt 1 target row to each native-frequency observation."""

    left = panel.copy()
    left[availability_column] = pd.to_datetime(left[availability_column], errors="coerce")
    left = left.dropna(subset=[availability_column]).sort_values(availability_column)
    target = targets.copy()
    target["date"] = pd.to_datetime(target["date"], errors="coerce")
    target_columns = ["date"]
    for horizon in FORWARD_HORIZONS:
        target_columns.extend(
            [
                f"exit_date_{horizon}d", f"fwd_ret_{horizon}d",
                f"max_upside_{horizon}d", f"max_downside_{horizon}d",
            ]
        )
    available = [column for column in target_columns if column in target.columns]
    target = target[available].dropna(subset=["date"]).sort_values("date")
    merged = pd.merge_asof(
        left,
        target,
        left_on=availability_column,
        right_on="date",
        direction="forward",
        tolerance=pd.to_timedelta(max_gap_days, unit="D"),
    )
    if "date_x" in merged.columns:
        merged = merged.rename(columns={"date_x": "date", "date_y": "entry_date"})
    elif "date" in merged.columns and availability_column != "date":
        merged = merged.rename(columns={"date": "entry_date"})
    for horizon in FORWARD_HORIZONS:
        exit_column = f"exit_date_{horizon}d"
        if exit_column in merged:
            merged[exit_column] = pd.to_datetime(merged[exit_column], errors="coerce")
            late = merged[exit_column].gt(HISTORICAL_END)
            merged.loc[
                late,
                [f"fwd_ret_{horizon}d", f"max_upside_{horizon}d", f"max_downside_{horizon}d"],
            ] = np.nan
    merged["sample_period"] = np.where(
        merged[availability_column].le(HISTORICAL_END),
        "HISTORICAL_2009-11_TO_2025-12",
        "OOS_2026",
    )
    return merged


def build_storage_panel(raw: pd.DataFrame, targets: pd.DataFrame) -> pd.DataFrame:
    storage = raw[["date", "value"]].copy()
    storage["date"] = pd.to_datetime(storage["date"], errors="coerce")
    storage["storage_bcf"] = pd.to_numeric(storage["value"], errors="coerce")
    storage = storage.dropna(subset=["date", "storage_bcf"]).sort_values("date")
    storage = storage.drop_duplicates("date", keep="last").reset_index(drop=True)
    iso = storage["date"].dt.isocalendar()
    storage["iso_year"] = iso.year.astype(int)
    storage["iso_week"] = iso.week.astype(int)
    lookup = storage.set_index(["iso_year", "iso_week"])["storage_bcf"]
    storage["previous_year_storage"] = [
        lookup.get((year - 1, week), np.nan)
        for year, week in zip(storage["iso_year"], storage["iso_week"])
    ]
    five_year_average: list[float] = []
    for year, week in zip(storage["iso_year"], storage["iso_week"]):
        prior = [lookup.get((year - lag, week), np.nan) for lag in range(1, 6)]
        valid = [value for value in prior if pd.notna(value)]
        five_year_average.append(float(np.mean(valid)) if len(valid) >= 3 else np.nan)
    storage["five_year_average"] = five_year_average
    storage["storage_surplus_5y_bcf"] = storage["storage_bcf"] - storage["five_year_average"]
    storage["storage_vs_5y_avg_bcf"] = storage["storage_surplus_5y_bcf"]
    storage["storage_vs_5y_avg_pct"] = storage["storage_surplus_5y_bcf"] / storage["five_year_average"]
    storage["storage_vs_previous_year_bcf"] = storage["storage_bcf"] - storage["previous_year_storage"]
    storage["weekly_injection_withdrawal"] = storage["storage_bcf"].diff()
    storage["surplus_change_4w"] = storage["storage_surplus_5y_bcf"].diff(4)
    storage["storage_balance_state"] = np.select(
        [storage["storage_surplus_5y_bcf"].lt(0), storage["storage_surplus_5y_bcf"].gt(0)],
        ["deficit", "surplus"],
        default="near_normal",
    )
    storage["storage_change_state"] = np.select(
        [storage["surplus_change_4w"].lt(0), storage["surplus_change_4w"].gt(0)],
        ["tightening", "loosening"],
        default="unchanged_or_unavailable",
    )
    # EIA working-gas week ends Friday and is normally released the next Thursday.
    storage["release_date"] = storage["date"] + pd.to_timedelta(6, unit="D")
    storage["source"] = "EIA v2 weekly Lower 48 working gas (NW2_EPG0_SWO_R48_BCF)"
    return attach_targets(storage.drop(columns="value"), targets)


def build_monthly_flow_panel(
    raw: pd.DataFrame,
    targets: pd.DataFrame,
    value_name: str,
    source: str,
) -> pd.DataFrame:
    panel = raw[["date", "value"]].copy()
    panel["period"] = pd.to_datetime(panel["date"], format="%Y-%m", errors="coerce")
    panel[value_name + "_mmcf"] = pd.to_numeric(panel["value"], errors="coerce")
    panel = panel.dropna(subset=["period", value_name + "_mmcf"]).sort_values("period")
    panel = panel.drop_duplicates("period", keep="last").reset_index(drop=True)
    days = panel["period"].dt.days_in_month
    panel[value_name] = panel[value_name + "_mmcf"] / days / 1_000.0
    panel[value_name + "_1m_change"] = panel[value_name].diff()
    panel[value_name + "_3m_change"] = panel[value_name].diff(3)
    panel[value_name + "_yoy_change"] = panel[value_name].diff(12)
    panel[value_name + "_rolling_trend"] = panel[value_name].rolling(3, min_periods=3).mean().diff()
    panel["observation_period_end"] = panel["period"] + pd.offsets.MonthEnd(0)
    # NGM values are treated as available at the end of the second following month.
    panel["release_date"] = panel["observation_period_end"] + pd.offsets.MonthEnd(2)
    panel["source"] = source
    return attach_targets(
        panel.drop(columns=["date", "value"]), targets, availability_column="release_date", max_gap_days=7
    )


def build_weather_panel(raw: pd.DataFrame, targets: pd.DataFrame) -> pd.DataFrame:
    weather = raw.copy()
    weather["period"] = pd.to_datetime(weather["period"], format="%Y%m", errors="coerce")
    weather["temperature_f"] = pd.to_numeric(weather["temperature_f"], errors="coerce")
    weather["temperature_anomaly_f"] = pd.to_numeric(
        weather["temperature_anomaly_f"], errors="coerce"
    )
    weather = weather.dropna(subset=["period", "temperature_f"]).sort_values("period")
    days = weather["period"].dt.days_in_month
    normal = weather["temperature_f"] - weather["temperature_anomaly_f"]
    weather["hdd_proxy"] = (65.0 - weather["temperature_f"]).clip(lower=0) * days
    weather["cdd_proxy"] = (weather["temperature_f"] - 65.0).clip(lower=0) * days
    weather["hdd_anomaly_proxy"] = weather["hdd_proxy"] - (65.0 - normal).clip(lower=0) * days
    weather["cdd_anomaly_proxy"] = weather["cdd_proxy"] - (normal - 65.0).clip(lower=0) * days
    weather["total_degree_day_proxy"] = weather["hdd_proxy"] + weather["cdd_proxy"]
    weather["observation_period_end"] = weather["period"] + pd.offsets.MonthEnd(0)
    weather["release_date"] = weather["observation_period_end"] + pd.offsets.BDay(1)
    weather["geography"] = "Contiguous United States"
    weather["weighting"] = "area-weighted national mean; not population weighted"
    weather["normal_baseline"] = "1991-2020"
    weather["source"] = "NOAA NCEI Climate at a Glance national monthly tavg"
    weather["limitations"] = (
        "Realized monthly area-weighted temperature proxy; derived HDD/CDD are not official "
        "population-weighted degree days and are not historical forecasts."
    )
    return attach_targets(weather, targets, availability_column="release_date", max_gap_days=7)


def build_cftc_panel(raw: pd.DataFrame, targets: pd.DataFrame) -> pd.DataFrame:
    cftc = raw.copy()
    cftc["as_of_date"] = pd.to_datetime(cftc["Report_Date_as_YYYY-MM-DD"], errors="coerce")
    mapping = {
        "M_Money_Positions_Long_All": "managed_money_long",
        "M_Money_Positions_Short_All": "managed_money_short",
        "Prod_Merc_Positions_Long_All": "producer_merchant_long",
        "Prod_Merc_Positions_Short_All": "producer_merchant_short",
        "Open_Interest_All": "open_interest",
    }
    for source, destination in mapping.items():
        cftc[destination] = pd.to_numeric(cftc[source], errors="coerce")
    cftc = cftc.dropna(subset=["as_of_date"]).sort_values("as_of_date")
    cftc = cftc.drop_duplicates("as_of_date", keep="last").reset_index(drop=True)
    cftc["managed_money_net"] = cftc["managed_money_long"] - cftc["managed_money_short"]
    cftc["producer_merchant_net"] = (
        cftc["producer_merchant_long"] - cftc["producer_merchant_short"]
    )
    cftc["managed_money_net_1w_change"] = cftc["managed_money_net"].diff()
    cftc["managed_money_net_4w_change"] = cftc["managed_money_net"].diff(4)
    reference = cftc.loc[cftc["as_of_date"].le(HISTORICAL_END), "managed_money_net"]
    cftc["managed_money_net_percentile"] = empirical_percentile(
        cftc["managed_money_net"], reference
    )
    ref_mean = reference.mean()
    ref_std = reference.std(ddof=1)
    cftc["managed_money_net_zscore"] = (cftc["managed_money_net"] - ref_mean) / ref_std
    if "release_date" in cftc:
        cftc["release_date"] = pd.to_datetime(cftc["release_date"], errors="coerce")
    else:
        cftc["release_date"] = cftc["as_of_date"] + pd.to_timedelta(3, unit="D")
    cftc["source"] = "CFTC Disaggregated Futures Only, Natural Gas NYMEX 023651"
    keep = [
        "as_of_date", "release_date", *mapping.values(), "managed_money_net",
        "producer_merchant_net", "managed_money_net_1w_change",
        "managed_money_net_4w_change", "managed_money_net_percentile",
        "managed_money_net_zscore", "source",
    ]
    return attach_targets(cftc[keep], targets, availability_column="release_date", max_gap_days=7)


def build_curve_panel(curves: Mapping[str, pd.DataFrame], targets: pd.DataFrame) -> pd.DataFrame:
    combined: pd.DataFrame | None = None
    for contract, raw in curves.items():
        frame = raw[["date", "value"]].copy()
        frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
        frame[contract] = pd.to_numeric(frame["value"], errors="coerce")
        frame = frame[["date", contract]].dropna().drop_duplicates("date", keep="last")
        combined = frame if combined is None else combined.merge(frame, on="date", how="outer")
    if combined is None:
        return pd.DataFrame()
    curve = combined.sort_values("date").reset_index(drop=True)
    for contract in ("c2", "c3", "c4"):
        curve[f"{contract}_minus_c1"] = curve[contract] - curve["c1"]
    curve["curve_state"] = np.select(
        [curve["c2_minus_c1"].gt(0), curve["c2_minus_c1"].lt(0)],
        ["contango", "backwardation"],
        default="flat_or_unavailable",
    )
    curve["release_date"] = curve["date"]
    curve["source"] = "EIA historical Henry Hub Natural Gas futures C1-C4"
    curve["current_curve_status"] = "PARTIAL: EIA futures history ends 2024-04-05"
    return attach_targets(curve, targets, availability_column="release_date", max_gap_days=3)


def season_phase(month: int) -> str:
    if month in (11, 12, 1, 2, 3):
        return "withdrawal"
    if month in (4, 10):
        return "shoulder_transition"
    return "injection"


def build_seasonality(targets: pd.DataFrame) -> pd.DataFrame:
    historical = targets.copy()
    historical["date"] = pd.to_datetime(historical["date"], errors="coerce")
    historical = historical.loc[historical["date"].between(HISTORICAL_START, HISTORICAL_END)]
    historical["calendar_month"] = historical["date"].dt.month
    historical["week_of_year"] = historical["date"].dt.isocalendar().week.astype(int)
    historical["season_phase"] = historical["calendar_month"].map(season_phase)
    rows: list[dict[str, object]] = []
    groupers = (
        ("calendar_month", "calendar_month"),
        ("week_of_year", "week_of_year"),
        ("season_phase", "season_phase"),
    )
    for bucket_type, column in groupers:
        for bucket, group in historical.groupby(column, sort=True):
            for horizon in FORWARD_HORIZONS:
                selected = group.dropna(
                    subset=[
                        f"fwd_ret_{horizon}d", f"max_upside_{horizon}d",
                        f"max_downside_{horizon}d",
                    ]
                )
                values = selected[f"fwd_ret_{horizon}d"]
                rows.append(
                    {
                        "bucket_type": bucket_type,
                        "bucket": bucket,
                        "horizon_days": horizon,
                        "n": len(selected),
                        "mean_forward_return": values.mean(),
                        "median_forward_return": values.median(),
                        "positive_rate": values.gt(0).mean() if len(values) else np.nan,
                        "p10": values.quantile(0.10),
                        "p90": values.quantile(0.90),
                        "max_upside_median": selected[f"max_upside_{horizon}d"].median(),
                        "max_downside_median": selected[f"max_downside_{horizon}d"].median(),
                    }
                )
    return pd.DataFrame(rows)


def default_specs() -> list[FundamentalSpec]:
    return [
        FundamentalSpec("storage", "Storage surplus vs 5Y", "level_bcf", "storage", "storage_surplus_5y_bcf", "weekly", "EIA", "Same-week trailing five-year seasonal average; release date approximated as following Thursday."),
        FundamentalSpec("storage", "Storage surplus change", "4W_change_bcf", "storage", "surplus_change_4w", "weekly", "EIA", "Same-week trailing five-year average; overlapping four-week change."),
        FundamentalSpec("storage", "Weekly injection/withdrawal", "1W_change_bcf", "storage", "weekly_injection_withdrawal", "weekly", "EIA", "Unadjusted seasonal storage change."),
        FundamentalSpec("production", "Dry gas production", "level_bcf_per_day", "production", "dry_gas_production", "monthly", "EIA", "Monthly totals converted to average Bcf/day; release date approximated."),
        FundamentalSpec("production", "Dry gas production", "3M_change_bcf_per_day", "production", "dry_gas_production_3m_change", "monthly", "EIA", "Monthly frequency and approximate release timing."),
        FundamentalSpec("lng", "U.S. LNG exports", "level_bcf_per_day", "lng", "lng_exports", "monthly", "EIA", "Aggregate monthly exports; no terminal-level history; release date approximated."),
        FundamentalSpec("lng", "U.S. LNG exports", "3M_change_bcf_per_day", "lng", "lng_exports_3m_change", "monthly", "EIA", "Aggregate monthly exports and approximate release timing."),
        FundamentalSpec("weather", "CONUS temperature anomaly", "level_f", "weather", "temperature_anomaly_f", "monthly", "NOAA NCEI", "Realized area-weighted monthly weather, not a forecast vintage or population-weighted series.", 3),
        FundamentalSpec("weather", "HDD proxy anomaly", "monthly_degree_days", "weather", "hdd_anomaly_proxy", "monthly", "NOAA NCEI derived", "Derived from national monthly mean temperature; not official population-weighted HDD.", 3),
        FundamentalSpec("weather", "CDD proxy anomaly", "monthly_degree_days", "weather", "cdd_anomaly_proxy", "monthly", "NOAA NCEI derived", "Derived from national monthly mean temperature; not official population-weighted CDD.", 3),
        FundamentalSpec("positioning", "Managed Money net", "contracts", "cftc", "managed_money_net", "weekly", "CFTC", "Futures-only positioning; context rather than a directional signal."),
        FundamentalSpec("positioning", "Managed Money net", "4W_change_contracts", "cftc", "managed_money_net_4w_change", "weekly", "CFTC", "Futures-only positioning; four-week change."),
        FundamentalSpec("positioning", "Managed Money net percentile", "historical_percentile", "cftc", "managed_money_net_percentile", "weekly", "CFTC", "Percentile uses only the 2009-2025 reference distribution."),
        FundamentalSpec("curve", "C2-C1 spread", "dollars_per_mmbtu", "curve", "c2_minus_c1", "daily", "EIA", "Historical only; EIA futures series ends 2024-04-05."),
        FundamentalSpec("curve", "C4-C1 spread", "dollars_per_mmbtu", "curve", "c4_minus_c1", "daily", "EIA", "Historical only; EIA futures series ends 2024-04-05."),
    ]


def run_relationships(
    panels: Mapping[str, pd.DataFrame], specs: Iterable[FundamentalSpec]
) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for spec in specs:
        panel = panels[spec.panel].copy()
        date_column = "release_date"
        panel[date_column] = pd.to_datetime(panel[date_column], errors="coerce")
        historical = panel.loc[
            panel[date_column].between(HISTORICAL_START, HISTORICAL_END)
        ]
        for horizon in FORWARD_HORIZONS:
            valid = historical[[date_column, spec.column, f"fwd_ret_{horizon}d"]].dropna()
            x = pd.to_numeric(valid[spec.column], errors="coerce")
            y = pd.to_numeric(valid[f"fwd_ret_{horizon}d"], errors="coerce")
            valid_mask = x.notna() & y.notna()
            x, y = x[valid_mask], y[valid_mask]
            if len(x) >= 8 and x.nunique() > 1 and y.nunique() > 1:
                spearman = stats.spearmanr(x, y)
                pearson = stats.pearsonr(x, y)
                effect = y.cov(x) / x.var(ddof=1) * x.std(ddof=1)
                rho, sp = float(spearman.statistic), float(spearman.pvalue)
                pr, pp = float(pearson.statistic), float(pearson.pvalue)
            else:
                effect = rho = sp = pr = pp = np.nan
            rows.append(
                {
                    "block": spec.block,
                    "variable": spec.variable,
                    "transformation": spec.transformation,
                    "frequency": spec.frequency,
                    "source": spec.source,
                    "horizon_days": horizon,
                    "n": len(x),
                    "effect_per_1sd": effect,
                    "effect_direction": "positive" if pd.notna(rho) and rho > 0 else "negative" if pd.notna(rho) and rho < 0 else "unclear",
                    "spearman_rho": rho,
                    "spearman_p_value": sp,
                    "pearson_r": pr,
                    "pearson_p_value": pp,
                    "start_date": valid[date_column].min(),
                    "end_date": valid[date_column].max(),
                    "target_standard_deviation": y.std(ddof=1),
                    "limitations": spec.limitations,
                }
            )
    output = pd.DataFrame(rows)
    output["fdr_q_value"] = np.nan
    for (_, horizon), indices in output.groupby(["block", "horizon_days"]).groups.items():
        output.loc[indices, "fdr_q_value"] = benjamini_hochberg(
            output.loc[indices, "spearman_p_value"]
        )
    return output


def assign_historical_quantiles(
    values: pd.Series, reference_dates: pd.Series, buckets: int
) -> tuple[pd.Series, list[float]]:
    reference = pd.to_numeric(values[reference_dates.le(HISTORICAL_END)], errors="coerce").dropna()
    if reference.nunique() < buckets:
        return pd.Series(pd.NA, index=values.index, dtype="object"), []
    edges = np.unique(reference.quantile(np.linspace(0, 1, buckets + 1)).to_numpy())
    if len(edges) < 3:
        return pd.Series(pd.NA, index=values.index, dtype="object"), []
    edges[0], edges[-1] = -np.inf, np.inf
    labels = [f"Q{index + 1}" for index in range(len(edges) - 1)]
    assigned = pd.cut(pd.to_numeric(values, errors="coerce"), bins=edges, labels=labels, include_lowest=True)
    return assigned.astype("object"), [float(value) for value in edges]


def run_bucket_analysis(
    panels: Mapping[str, pd.DataFrame], specs: Iterable[FundamentalSpec]
) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for spec in specs:
        panel = panels[spec.panel].copy()
        panel["release_date"] = pd.to_datetime(panel["release_date"], errors="coerce")
        panel["bucket"], _ = assign_historical_quantiles(
            panel[spec.column], panel["release_date"], spec.buckets
        )
        historical = panel.loc[panel["release_date"].between(HISTORICAL_START, HISTORICAL_END)]
        for bucket, group in historical.dropna(subset=["bucket"]).groupby("bucket", sort=True):
            for horizon in FORWARD_HORIZONS:
                values = group[f"fwd_ret_{horizon}d"].dropna()
                rows.append(
                    {
                        "block": spec.block,
                        "variable": spec.variable,
                        "transformation": spec.transformation,
                        "bucket": bucket,
                        "horizon_days": horizon,
                        "n": len(values),
                        "median_forward_return": values.median(),
                        "positive_rate": values.gt(0).mean() if len(values) else np.nan,
                        "p10": values.quantile(0.10),
                        "p90": values.quantile(0.90),
                    }
                )
    return pd.DataFrame(rows)


def bucket_monotonicity(bucket_rows: pd.DataFrame) -> str:
    correlations: list[float] = []
    for _, group in bucket_rows.groupby("horizon_days"):
        ordered = group.sort_values("bucket")
        if len(ordered) >= 3:
            correlations.append(
                pd.Series(np.arange(len(ordered))).corr(
                    ordered["median_forward_return"].reset_index(drop=True), method="spearman"
                )
            )
    valid = [value for value in correlations if pd.notna(value)]
    if len(valid) >= 2 and sum(value >= 0.7 for value in valid) >= 2:
        return "broadly_increasing"
    if len(valid) >= 2 and sum(value <= -0.7 for value in valid) >= 2:
        return "broadly_decreasing"
    return "mixed_or_non_monotonic" if valid else "not_evaluated"


def summarize_interaction(
    frame: pd.DataFrame,
    interaction: str,
    cell_columns: list[str],
    minimum_n: int = MIN_INTERACTION_N,
) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    historical = frame.loc[pd.to_datetime(frame["release_date"]).le(HISTORICAL_END)].copy()
    for keys, group in historical.dropna(subset=cell_columns).groupby(cell_columns, observed=True):
        key_values = keys if isinstance(keys, tuple) else (keys,)
        definition = " | ".join(
            f"{column}={value}" for column, value in zip(cell_columns, key_values)
        )
        for horizon in FORWARD_HORIZONS:
            values = group[f"fwd_ret_{horizon}d"].dropna()
            unconditional = historical[f"fwd_ret_{horizon}d"].dropna().median()
            rows.append(
                {
                    "interaction": interaction,
                    "cell_definition": definition,
                    "horizon_days": horizon,
                    "n": len(values),
                    "median_forward_return": values.median(),
                    "positive_rate": values.gt(0).mean() if len(values) else np.nan,
                    "unconditional_median": unconditional,
                    "median_difference": values.median() - unconditional,
                    "sample_status": "adequate" if len(values) >= minimum_n else "descriptive_insufficient",
                }
            )
    return pd.DataFrame(rows)


def build_evidence_table(
    relationships: pd.DataFrame,
    buckets: pd.DataFrame,
    panels: Mapping[str, pd.DataFrame],
    specs: Iterable[FundamentalSpec],
) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for spec in specs:
        selected = relationships.loc[
            relationships["variable"].eq(spec.variable)
            & relationships["transformation"].eq(spec.transformation)
        ].set_index("horizon_days")
        bucket_selected = buckets.loc[
            buckets["variable"].eq(spec.variable)
            & buckets["transformation"].eq(spec.transformation)
        ]
        rhos = [selected.at[h, "spearman_rho"] if h in selected.index else np.nan for h in FORWARD_HORIZONS]
        effects = [selected.at[h, "effect_per_1sd"] if h in selected.index else np.nan for h in FORWARD_HORIZONS]
        q_values = [selected.at[h, "fdr_q_value"] if h in selected.index else np.nan for h in FORWARD_HORIZONS]
        sample_sizes = [int(selected.at[h, "n"]) if h in selected.index else 0 for h in FORWARD_HORIZONS]
        signs = [np.sign(value) for value in rhos if pd.notna(value) and value != 0]
        consistent = len(signs) >= 2 and len(set(signs)) == 1
        ratios = []
        for horizon, effect in zip(FORWARD_HORIZONS, effects):
            if horizon in selected.index:
                target_std = selected.at[horizon, "target_standard_deviation"]
                if pd.notna(effect) and pd.notna(target_std) and target_std > 0:
                    ratios.append(abs(effect) / target_std)
        material = bool(ratios and np.nanmedian(ratios) >= 0.10)
        monotonicity = bucket_monotonicity(bucket_selected)

        panel = panels[spec.panel].copy()
        panel["release_date"] = pd.to_datetime(panel["release_date"], errors="coerce")
        hist = panel.loc[panel["release_date"].between(HISTORICAL_START, HISTORICAL_END)]
        split = HISTORICAL_START + (HISTORICAL_END - HISTORICAL_START) / 2
        split_signs: list[float] = []
        for subset in (hist.loc[hist["release_date"].le(split)], hist.loc[hist["release_date"].gt(split)]):
            valid = subset[[spec.column, "fwd_ret_20d"]].dropna()
            if len(valid) >= 20 and valid[spec.column].nunique() > 1:
                split_signs.append(np.sign(stats.spearmanr(valid[spec.column], valid["fwd_ret_20d"]).statistic))
        stability = "stable_direction" if len(split_signs) == 2 and split_signs[0] == split_signs[1] else "mixed_or_unavailable"
        sufficient = min(sample_sizes) >= (100 if spec.frequency == "daily" else 60)
        fdr_count = sum(pd.notna(value) and value <= 0.10 for value in q_values)
        if not sufficient:
            evidence_status = "insufficient_sample"
        elif consistent and material and fdr_count >= 2 and stability == "stable_direction" and monotonicity != "mixed_or_non_monotonic":
            evidence_status = "relatively_robust"
        elif consistent and material and (fdr_count >= 1 or monotonicity in {"broadly_increasing", "broadly_decreasing"}):
            evidence_status = "usable"
        else:
            evidence_status = "weak"
        median_rho = float(np.nanmedian(rhos)) if any(pd.notna(value) for value in rhos) else np.nan
        direction = "positive" if median_rho > 0 else "negative" if median_rho < 0 else "unclear"
        rows.append(
            {
                "block": spec.block,
                "variable": spec.variable,
                "transformation": spec.transformation,
                "frequency": spec.frequency,
                "source": spec.source,
                "start_date": selected["start_date"].min() if not selected.empty else pd.NaT,
                "end_date": selected["end_date"].max() if not selected.empty else pd.NaT,
                "n": min(sample_sizes),
                "effect_5d": effects[0], "effect_10d": effects[1], "effect_20d": effects[2],
                "spearman_5d": rhos[0], "spearman_10d": rhos[1], "spearman_20d": rhos[2],
                "q_5d": q_values[0], "q_10d": q_values[1], "q_20d": q_values[2],
                "bucket_monotonicity": monotonicity,
                "economic_materiality": "material" if material else "small_or_unclear",
                "stability": stability,
                "evidence_status": evidence_status,
                "interpretation": f"Historically {direction} association with NG forward returns; no trade label assigned.",
                "limitations": spec.limitations,
            }
        )
    output = pd.DataFrame(rows)
    validate_required_columns(output, REQUIRED_EVIDENCE_COLUMNS, "evidence")
    return output


def validate_required_columns(frame: pd.DataFrame, required: set[str], name: str) -> None:
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"{name} missing required columns: {sorted(missing)}")


def validate_no_pseudo_replication(panels: Mapping[str, pd.DataFrame]) -> None:
    for name, panel in panels.items():
        if name in {"storage", "cftc"} and panel["release_date"].duplicated().any():
            raise ValueError(f"{name} contains duplicate weekly release observations")
        if name in {"production", "lng", "weather"} and panel["period"].duplicated().any():
            raise ValueError(f"{name} contains duplicate monthly observations")


def validate_weather_separation(historical: pd.DataFrame, current: pd.DataFrame) -> None:
    forbidden = {"forecast_temperature_f", "short_forecast", "forecast_horizon"}
    if forbidden.intersection(historical.columns):
        raise ValueError("Current forecast fields leaked into historical weather")
    if "dataset_type" in current and not current["dataset_type"].eq("current_forecast").all():
        raise ValueError("Current weather rows must be explicitly labeled current_forecast")


def validate_snapshot(snapshot: pd.DataFrame) -> None:
    validate_required_columns(snapshot, REQUIRED_SNAPSHOT_COLUMNS, "snapshot")
    if snapshot[["observation_date", "collection_date", "freshness"]].isna().any().any():
        raise ValueError("Snapshot freshness metadata cannot be null")
