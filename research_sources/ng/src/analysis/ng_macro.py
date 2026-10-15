"""Fast historical Macro -> Natural Gas evidence utilities.

The module deliberately consumes the repository's frozen regime and feature
outputs.  It does not fit, relabel, or otherwise modify the macro regime.
Historical results are descriptive conditional / ex-post evidence, not a
reconstructed real-time trading signal.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats


HISTORICAL_START = pd.Timestamp("2009-11-01")
HISTORICAL_END = pd.Timestamp("2025-12-31")
FORWARD_HORIZONS = (5, 10, 20)
BACKWARD_HORIZONS = (1, 5, 20, 60)
ROLL_SAMPLES = (
    "ALL",
    "EXCLUDE_RETURN_ROLL_SUSPECTS",
    "EXCLUDE_RETURN_OR_VOLUME_ROLL_SUSPECTS",
)
REQUIRED_EVIDENCE_COLUMNS = {
    "variable", "economic_block", "transformation", "analysis_type",
    "effect_5d", "effect_10d", "effect_20d", "n_5d", "n_10d", "n_20d",
    "spearman_5d", "spearman_10d", "spearman_20d", "q_5d", "q_10d", "q_20d",
    "regression_effect", "rolling_sign_stability", "bucket_monotonicity",
    "roll_robustness", "statistical_significance", "economic_materiality",
    "evidence_status", "interpretation", "limitations",
}


@dataclass(frozen=True)
class VariableSpec:
    variable: str
    economic_block: str
    transformation: str
    column: str
    frequency: str
    core_bucket: bool = False
    rolling_stability: bool = False


def _numeric(frame: pd.DataFrame, columns: Iterable[str]) -> pd.DataFrame:
    output = frame.copy()
    for column in columns:
        output[column] = pd.to_numeric(output[column], errors="coerce")
    return output


def _future_window(values: pd.Series, horizon: int, operation: str) -> pd.Series:
    """Aggregate the next ``horizon`` rows, strictly excluding the entry row."""

    future = pd.concat(
        [pd.to_numeric(values, errors="coerce").shift(-step) for step in range(1, horizon + 1)],
        axis=1,
    )
    complete = future.notna().sum(axis=1).eq(horizon)
    result = future.max(axis=1) if operation == "max" else future.min(axis=1)
    return result.where(complete)


def _future_any(values: pd.Series, horizon: int) -> pd.Series:
    """Whether a flag occurs from the entry row through the future exit row."""

    window = pd.concat(
        [values.astype("boolean").fillna(False).shift(-step) for step in range(0, horizon + 1)],
        axis=1,
    )
    complete = window.notna().sum(axis=1).eq(horizon + 1)
    return window.fillna(False).any(axis=1).where(complete, False).astype(bool)


def prepare_ng_target_panel(
    prices: pd.DataFrame,
    return_suspect_dates: Iterable[pd.Timestamp] = (),
    volume_suspect_dates: Iterable[pd.Timestamp] = (),
) -> pd.DataFrame:
    """Create backward/forward NG targets on valid trading rows.

    Forward returns and path extrema use rows ``t+1`` through ``t+h``.  This
    explicitly excludes the entry-day return and prevents future-row leakage
    into explanatory variables.
    """

    required = {"date", "Close", "High", "Low", "Volume"}
    missing = required.difference(prices.columns)
    if missing:
        raise KeyError(f"Missing NG price columns: {sorted(missing)}")

    panel = prices.copy()
    panel["date"] = pd.to_datetime(panel["date"], errors="coerce")
    panel = _numeric(panel, ["Close", "High", "Low", "Volume"])
    panel = (
        panel.dropna(subset=["date", "Close", "High", "Low"])
        .sort_values("date")
        .drop_duplicates("date", keep="last")
        .reset_index(drop=True)
    )
    positive = panel["Close"].gt(0)
    log_return = np.log(panel["Close"].where(positive)).diff()

    for horizon in BACKWARD_HORIZONS:
        panel[f"ret_{horizon}d"] = panel["Close"] / panel["Close"].shift(horizon) - 1.0
    for horizon in (5, 20, 60):
        panel[f"HV{horizon}"] = log_return.rolling(horizon, min_periods=horizon).std(ddof=1) * np.sqrt(252.0)
    panel["HV5_HV20_ratio"] = panel["HV5"] / panel["HV20"].replace(0, np.nan)
    panel["HV20_HV60_ratio"] = panel["HV20"] / panel["HV60"].replace(0, np.nan)

    return_dates = {pd.Timestamp(value).normalize() for value in return_suspect_dates}
    volume_dates = {pd.Timestamp(value).normalize() for value in volume_suspect_dates}
    panel["return_roll_suspect"] = panel["date"].dt.normalize().isin(return_dates)
    panel["volume_roll_suspect"] = panel["date"].dt.normalize().isin(volume_dates)

    for horizon in FORWARD_HORIZONS:
        exit_close = panel["Close"].shift(-horizon)
        panel[f"exit_date_{horizon}d"] = panel["date"].shift(-horizon)
        panel[f"fwd_ret_{horizon}d"] = (exit_close / panel["Close"] - 1.0).where(
            panel["Close"].gt(0) & exit_close.gt(0)
        )
        panel[f"max_upside_{horizon}d"] = (
            _future_window(panel["High"], horizon, "max") / panel["Close"] - 1.0
        ).where(panel["Close"].gt(0))
        panel[f"max_downside_{horizon}d"] = (
            _future_window(panel["Low"], horizon, "min") / panel["Close"] - 1.0
        ).where(panel["Close"].gt(0))
        panel[f"return_roll_suspect_{horizon}d"] = _future_any(
            panel["return_roll_suspect"], horizon
        )
        panel[f"volume_roll_suspect_{horizon}d"] = _future_any(
            panel["volume_roll_suspect"], horizon
        )

    panel["sample_period"] = np.select(
        [panel["date"].between(HISTORICAL_START, HISTORICAL_END), panel["date"].gt(HISTORICAL_END)],
        ["HISTORICAL_2009-11_TO_2025-12", "OOS_2026"],
        default="PRE_SAMPLE",
    )
    return panel


def build_variable_specs() -> list[VariableSpec]:
    """Return the intentionally compact, predefined explanatory set."""

    specs = [
        VariableSpec("Growth_Momentum", "growth", "level", "Growth_Momentum", "monthly", True),
        VariableSpec("Growth_Momentum", "growth", "1M_change", "Growth_Momentum_1m_change", "monthly"),
        VariableSpec("Inflation_Momentum", "inflation", "level", "Inflation_Momentum", "monthly", True),
        VariableSpec("Inflation_Momentum", "inflation", "1M_change", "Inflation_Momentum_1m_change", "monthly"),
        VariableSpec("ISM Manufacturing PMI", "growth", "level", "ISM_Manufacturing_PMI", "monthly"),
        VariableSpec("ISM Manufacturing PMI", "growth", "distance_from_50", "ISM_Manufacturing_distance_50", "monthly"),
        VariableSpec("ISM Manufacturing PMI", "growth", "1M_change", "ISM_Manufacturing_1m_change", "monthly"),
        VariableSpec("ISM Services PMI", "growth", "level", "ISM_Services_PMI", "monthly"),
        VariableSpec("ISM Services PMI", "growth", "distance_from_50", "ISM_Services_distance_50", "monthly"),
        VariableSpec("ISM Services PMI", "growth", "1M_change", "ISM_Services_1m_change", "monthly"),
        VariableSpec("Initial Claims 4W MA", "growth", "level", "Initial_Claims_4W_MA", "monthly"),
        VariableSpec("Initial Claims 4W MA", "growth", "1M_change", "Initial_Claims_1m_change", "monthly"),
        VariableSpec("Unemployment Rate", "growth", "level", "Unemployment_Rate", "monthly"),
        VariableSpec("Unemployment Rate", "growth", "3M_change", "Unemployment_3m_change", "monthly"),
        VariableSpec("Real GDP growth", "growth", "level", "GDP_Real_YoY", "monthly"),
        VariableSpec("Fed Funds Rate", "rates_policy", "level", "Fed_Funds_Rate", "monthly"),
        VariableSpec("5Y5Y inflation expectation", "rates_policy", "level", "US_5Y5Y_Forward_Inflation", "monthly"),
        VariableSpec("DXY", "usd", "level", "DXY_level", "daily"),
        VariableSpec("DXY", "usd", "5D_return", "DXY_return_5d", "daily"),
        VariableSpec("DXY", "usd", "20D_return", "DXY_return_20d", "daily", True, True),
        VariableSpec("US 2Y", "rates_policy", "level", "US_2Y_level", "daily"),
        VariableSpec("US 2Y", "rates_policy", "5D_bp_change", "US_2Y_change_5d_bp", "daily"),
        VariableSpec("US 2Y", "rates_policy", "20D_bp_change", "US_2Y_change_20d_bp", "daily"),
        VariableSpec("US 10Y", "rates_policy", "level", "US_10Y_level", "daily"),
        VariableSpec("US 10Y", "rates_policy", "5D_bp_change", "US_10Y_change_5d_bp", "daily"),
        VariableSpec("US 10Y", "rates_policy", "20D_bp_change", "US_10Y_change_20d_bp", "daily"),
        VariableSpec("US 10Y real yield", "rates_policy", "level", "US_10Y_real_yield_level", "daily", True, True),
        VariableSpec("US 10Y real yield", "rates_policy", "5D_bp_change", "US_10Y_real_yield_change_5d_bp", "daily"),
        VariableSpec("US 10Y real yield", "rates_policy", "20D_bp_change", "US_10Y_real_yield_change_20d_bp", "daily"),
        VariableSpec("2s10s", "rates_policy", "level", "curve_2s10s_level", "daily", True, True),
        VariableSpec("2s10s", "rates_policy", "20D_bp_change", "curve_2s10s_change_20d_bp", "daily"),
        VariableSpec("VIX", "risk_volatility", "level", "VIX_level", "daily", True, True),
        VariableSpec("VIX", "risk_volatility", "5D_change", "VIX_change_5d", "daily"),
        VariableSpec("VIX", "risk_volatility", "20D_change", "VIX_change_20d", "daily"),
        VariableSpec("MOVE", "risk_volatility", "level", "MOVE_level", "daily", True, True),
        VariableSpec("MOVE", "risk_volatility", "5D_change", "MOVE_change_5d", "daily"),
        VariableSpec("MOVE", "risk_volatility", "20D_change", "MOVE_change_20d", "daily"),
        VariableSpec("Nasdaq100 Futures", "cross_asset", "5D_return", "NQ_return_5d", "daily"),
        VariableSpec("Nasdaq100 Futures", "cross_asset", "20D_return", "NQ_return_20d", "daily", False, True),
        VariableSpec("Copper Futures", "cross_asset", "5D_return", "Copper_return_5d", "daily"),
        VariableSpec("Copper Futures", "cross_asset", "20D_return", "Copper_return_20d", "daily", False, True),
        VariableSpec("Gold", "cross_asset", "20D_return", "Gold_return_20d", "daily"),
        VariableSpec("Wheat", "cross_asset", "20D_return", "Wheat_return_20d", "daily"),
        VariableSpec("SKEW", "risk_volatility", "level", "SKEW_level", "daily"),
    ]
    if any("natural_gas" in spec.column.lower() or spec.variable.lower().startswith("natural gas") for spec in specs):
        raise ValueError("Natural Gas-derived explanatory variables are prohibited.")
    return specs


def prepare_daily_macro(daily: pd.DataFrame) -> pd.DataFrame:
    output = daily.copy()
    output["date"] = pd.to_datetime(output.pop("Date"), errors="coerce")
    numeric_columns = [column for column in output.columns if column != "date"]
    output = _numeric(output, numeric_columns).sort_values("date").drop_duplicates("date")

    def level(source: str, destination: str) -> None:
        output[destination] = output[source]

    def change(source: str, destination: str, periods: int, scale: float = 1.0) -> None:
        output[destination] = output[source].diff(periods) * scale

    def pct(source: str, destination: str, periods: int) -> None:
        output[destination] = output[source].pct_change(periods, fill_method=None)

    level("DXY", "DXY_level")
    pct("DXY", "DXY_return_5d", 5)
    pct("DXY", "DXY_return_20d", 20)
    for source, stem in (
        ("US_2Y", "US_2Y"),
        ("US_10Y", "US_10Y"),
        ("US_10Y_TIPS_Real_Yield", "US_10Y_real_yield"),
    ):
        level(source, f"{stem}_level")
        change(source, f"{stem}_change_5d_bp", 5, 100.0)
        change(source, f"{stem}_change_20d_bp", 20, 100.0)
    level("US_2Y10Y_Spread", "curve_2s10s_level")
    change("US_2Y10Y_Spread", "curve_2s10s_change_20d_bp", 20, 100.0)
    for source in ("VIX", "MOVE"):
        level(source, f"{source}_level")
        change(source, f"{source}_change_5d", 5)
        change(source, f"{source}_change_20d", 20)
    for source, stem in (
        ("Nasdaq100_Futures", "NQ"),
        ("Copper_Futures", "Copper"),
    ):
        pct(source, f"{stem}_return_5d", 5)
        pct(source, f"{stem}_return_20d", 20)
    pct("Gold_Futures", "Gold_return_20d", 20)
    pct("Wheat_Futures", "Wheat_return_20d", 20)
    level("SKEW", "SKEW_level")
    return output


def prepare_monthly_macro(monthly: pd.DataFrame, states: pd.DataFrame) -> pd.DataFrame:
    raw = monthly.copy()
    raw["date"] = pd.to_datetime(raw["AsOf_Date"], errors="coerce")
    raw["period"] = pd.to_datetime(raw["Period_End"], errors="coerce").dt.to_period("M")
    state = states.copy()
    state["date"] = pd.to_datetime(state.pop("Date"), errors="coerce")
    state["period"] = state["date"].dt.to_period("M")
    output = raw.merge(state, on="period", how="left", suffixes=("", "_state"), validate="one_to_one")
    if "date_state" in output:
        output = output.drop(columns="date_state")
    output = output.sort_values("date").reset_index(drop=True)
    output["Growth_Momentum_1m_change"] = output["Growth_Momentum"].diff()
    output["Inflation_Momentum_1m_change"] = output["Inflation_Momentum"].diff()
    output["ISM_Manufacturing_distance_50"] = output["ISM_Manufacturing_PMI"] - 50.0
    output["ISM_Manufacturing_1m_change"] = output["ISM_Manufacturing_PMI"].diff()
    output["ISM_Services_distance_50"] = output["ISM_Services_PMI"] - 50.0
    output["ISM_Services_1m_change"] = output["ISM_Services_PMI"].diff()
    output["Initial_Claims_1m_change"] = output["Initial_Claims_4W_MA"].diff()
    output["Unemployment_3m_change"] = output["Unemployment_Rate"].diff(3)
    output["Growth_Inflation_Clock"] = np.select(
        [
            output["Growth_Momentum"].ge(0) & output["Inflation_Momentum"].ge(0),
            output["Growth_Momentum"].ge(0) & output["Inflation_Momentum"].lt(0),
            output["Growth_Momentum"].lt(0) & output["Inflation_Momentum"].ge(0),
            output["Growth_Momentum"].lt(0) & output["Inflation_Momentum"].lt(0),
        ],
        ["growth_up_inflation_up", "growth_up_inflation_down", "growth_down_inflation_up", "growth_down_inflation_down"],
        default="unavailable",
    )
    return output


def attach_targets(
    signals: pd.DataFrame,
    targets: pd.DataFrame,
    *,
    tolerance_days: int = 3,
) -> pd.DataFrame:
    """Backward-asof attach an NG entry row to a dated macro observation."""

    left = signals.sort_values("date").copy()
    right = targets.sort_values("date").copy().rename(columns={"date": "entry_date"})
    merged = pd.merge_asof(
        left,
        right,
        left_on="date",
        right_on="entry_date",
        direction="backward",
        tolerance=pd.Timedelta(days=tolerance_days),
    )
    merged["entry_lag_days"] = (merged["date"] - merged["entry_date"]).dt.days
    return merged


def attach_frozen_regime(frame: pd.DataFrame, regimes: pd.DataFrame) -> pd.DataFrame:
    labels = regimes.copy()
    labels["date"] = pd.to_datetime(labels["date"], errors="coerce")
    labels["period"] = labels["date"].dt.to_period("M")
    labels = labels[["period", "run_id", "cluster", "regime"]].drop_duplicates("period")
    output = frame.copy()
    output["period"] = output["date"].dt.to_period("M")
    return output.merge(labels, on="period", how="left", validate="many_to_one")


def historical_only(frame: pd.DataFrame) -> pd.DataFrame:
    output = frame.loc[frame["date"].between(HISTORICAL_START, HISTORICAL_END)].copy()
    for horizon in FORWARD_HORIZONS:
        exit_column = f"exit_date_{horizon}d"
        if exit_column not in output:
            continue
        invalid = pd.to_datetime(output[exit_column], errors="coerce").gt(HISTORICAL_END)
        for stem in ("fwd_ret", "max_upside", "max_downside"):
            column = f"{stem}_{horizon}d"
            if column in output:
                output.loc[invalid, column] = np.nan
    return output


def correlation_metrics(x: pd.Series, y: pd.Series) -> dict[str, float | int]:
    valid = pd.DataFrame({"x": pd.to_numeric(x, errors="coerce"), "y": pd.to_numeric(y, errors="coerce")}).dropna()
    if len(valid) < 3 or valid["x"].nunique() < 2 or valid["y"].nunique() < 2:
        return {
            "N": int(len(valid)),
            "spearman_rho": np.nan,
            "spearman_p_value": np.nan,
            "pearson_r": np.nan,
            "pearson_p_value": np.nan,
            "target_standard_deviation": np.nan,
            "effect_per_1sd": np.nan,
        }
    spearman = stats.spearmanr(valid["x"], valid["y"])
    pearson = stats.pearsonr(valid["x"], valid["y"])
    target_std = float(valid["y"].std(ddof=0))
    return {
        "N": int(len(valid)),
        "spearman_rho": float(spearman.statistic),
        "spearman_p_value": float(spearman.pvalue),
        "pearson_r": float(pearson.statistic),
        "pearson_p_value": float(pearson.pvalue),
        "target_standard_deviation": target_std,
        "effect_per_1sd": float(pearson.statistic) * target_std,
    }


def benjamini_hochberg(p_values: pd.Series) -> pd.Series:
    """Deterministic Benjamini-Hochberg adjusted q-values, preserving NaNs."""

    p = pd.to_numeric(p_values, errors="coerce")
    valid = p.dropna()
    result = pd.Series(np.nan, index=p.index, dtype=float)
    if valid.empty:
        return result
    order = valid.sort_values(kind="mergesort").index
    ranked = valid.loc[order].to_numpy(dtype=float)
    m = len(ranked)
    adjusted = ranked * m / np.arange(1, m + 1)
    adjusted = np.minimum.accumulate(adjusted[::-1])[::-1]
    result.loc[order] = np.clip(adjusted, 0.0, 1.0)
    return result


def _sample_mask(frame: pd.DataFrame, horizon: int, sample: str) -> pd.Series:
    if sample == "ALL":
        return pd.Series(True, index=frame.index)
    return_flag = frame[f"return_roll_suspect_{horizon}d"].astype("boolean").fillna(False).astype(bool)
    if sample == "EXCLUDE_RETURN_ROLL_SUSPECTS":
        return ~return_flag
    if sample == "EXCLUDE_RETURN_OR_VOLUME_ROLL_SUSPECTS":
        volume_flag = frame[f"volume_roll_suspect_{horizon}d"].astype("boolean").fillna(False).astype(bool)
        return ~(return_flag | volume_flag)
    raise ValueError(f"Unknown roll sample: {sample}")


def run_relationships(
    daily_signals: pd.DataFrame,
    monthly_signals: pd.DataFrame,
    specs: list[VariableSpec],
    *,
    lagged: bool = False,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for spec in specs:
        source = daily_signals if spec.frequency == "daily" else monthly_signals
        lags = (0, 5, 20) if lagged and spec.frequency == "daily" else ((0, 1) if lagged else (0,))
        for lag in lags:
            x = source[spec.column].shift(lag)
            for horizon in FORWARD_HORIZONS:
                metrics = correlation_metrics(x, source[f"fwd_ret_{horizon}d"])
                rows.append(
                    {
                        "variable": spec.variable,
                        "economic_block": spec.economic_block,
                        "transformation": spec.transformation,
                        "frequency": spec.frequency,
                        "lag_observations": int(lag),
                        "lag_label": f"{lag}D" if spec.frequency == "daily" else ("current" if lag == 0 else "prior_observation"),
                        "horizon_days": horizon,
                        **metrics,
                    }
                )
    output = pd.DataFrame(rows)
    output["spearman_q_value"] = output.groupby("horizon_days", group_keys=False)["spearman_p_value"].apply(benjamini_hochberg)
    output["pearson_q_value"] = output.groupby("horizon_days", group_keys=False)["pearson_p_value"].apply(benjamini_hochberg)
    return output.sort_values(["variable", "transformation", "lag_observations", "horizon_days"]).reset_index(drop=True)


def run_roll_sensitivity(
    daily_signals: pd.DataFrame,
    monthly_signals: pd.DataFrame,
    specs: list[VariableSpec],
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for spec in specs:
        source = daily_signals if spec.frequency == "daily" else monthly_signals
        for horizon in FORWARD_HORIZONS:
            for sample in ROLL_SAMPLES:
                selected = source.loc[_sample_mask(source, horizon, sample)]
                metrics = correlation_metrics(selected[spec.column], selected[f"fwd_ret_{horizon}d"])
                rows.append(
                    {
                        "analysis_type": "continuous_relationship",
                        "variable": spec.variable,
                        "economic_block": spec.economic_block,
                        "transformation": spec.transformation,
                        "frequency": spec.frequency,
                        "horizon_days": horizon,
                        "sample": sample,
                        **metrics,
                    }
                )
    output = pd.DataFrame(rows)
    output["spearman_q_value"] = output.groupby(["sample", "horizon_days"], group_keys=False)["spearman_p_value"].apply(benjamini_hochberg)
    all_effect = output.loc[output["sample"].eq("ALL"), ["variable", "transformation", "horizon_days", "spearman_rho"]].rename(columns={"spearman_rho": "all_sample_spearman"})
    output = output.merge(all_effect, on=["variable", "transformation", "horizon_days"], how="left", validate="many_to_one")
    output["direction_vs_all"] = np.where(
        np.sign(output["spearman_rho"].fillna(0)) == np.sign(output["all_sample_spearman"].fillna(0)),
        "same",
        "flipped",
    )
    output.loc[output["sample"].eq("ALL"), "direction_vs_all"] = "reference"
    return output.sort_values(["variable", "transformation", "horizon_days", "sample"]).reset_index(drop=True)


def build_regime_observations(regimes: pd.DataFrame, targets: pd.DataFrame) -> pd.DataFrame:
    signals = regimes.copy()
    signals["date"] = pd.to_datetime(signals["date"], errors="coerce")
    attached = attach_targets(signals, targets)
    rows: list[pd.DataFrame] = []
    for horizon in FORWARD_HORIZONS:
        columns = [
            "date", "entry_date", "entry_lag_days", "run_id", "cluster", "regime",
            f"exit_date_{horizon}d",
            f"fwd_ret_{horizon}d", f"max_upside_{horizon}d", f"max_downside_{horizon}d",
            f"return_roll_suspect_{horizon}d", f"volume_roll_suspect_{horizon}d",
        ]
        part = attached[columns].copy()
        part = part.rename(
            columns={
                "date": "signal_date",
                f"exit_date_{horizon}d": "exit_date",
                f"fwd_ret_{horizon}d": "forward_return",
                f"max_upside_{horizon}d": "max_upside",
                f"max_downside_{horizon}d": "max_downside",
                f"return_roll_suspect_{horizon}d": "return_roll_suspect",
                f"volume_roll_suspect_{horizon}d": "volume_roll_suspect",
            }
        )
        part["horizon_days"] = horizon
        rows.append(part)
    return pd.concat(rows, ignore_index=True).sort_values(["signal_date", "horizon_days"]).reset_index(drop=True)


def summarize_regime_distributions(observations: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for sample in ROLL_SAMPLES:
        if sample == "ALL":
            selected = observations
        elif sample == "EXCLUDE_RETURN_ROLL_SUSPECTS":
            selected = observations.loc[~observations["return_roll_suspect"]]
        else:
            selected = observations.loc[~(observations["return_roll_suspect"] | observations["volume_roll_suspect"])]
        for (horizon, regime), group in selected.groupby(["horizon_days", "regime"], sort=True):
            returns = group["forward_return"].dropna()
            upside = group["max_upside"].dropna()
            downside = group["max_downside"].dropna()
            rows.append(
                {
                    "sample": sample,
                    "horizon_days": int(horizon),
                    "regime": regime,
                    "N": int(len(returns)),
                    "mean_forward_return": returns.mean(),
                    "median_forward_return": returns.median(),
                    "positive_rate": returns.gt(0).mean(),
                    "p10": returns.quantile(0.10),
                    "p25": returns.quantile(0.25),
                    "p75": returns.quantile(0.75),
                    "p90": returns.quantile(0.90),
                    "mean_max_upside": upside.mean(),
                    "median_max_upside": upside.median(),
                    "mean_max_downside": downside.mean(),
                    "median_max_downside": downside.median(),
                }
            )
    return pd.DataFrame(rows).sort_values(["sample", "horizon_days", "regime"]).reset_index(drop=True)


def run_bucket_analysis(
    daily_signals: pd.DataFrame,
    monthly_signals: pd.DataFrame,
    specs: list[VariableSpec],
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for spec in [item for item in specs if item.core_bucket]:
        source = daily_signals if spec.frequency == "daily" else monthly_signals
        base = source[[spec.column, *[f"fwd_ret_{h}d" for h in FORWARD_HORIZONS]]].dropna(subset=[spec.column]).copy()
        quantiles = 5 if len(base) >= 100 and base[spec.column].nunique() >= 5 else 3
        try:
            base["bucket"] = pd.qcut(base[spec.column], q=quantiles, labels=False, duplicates="drop") + 1
        except ValueError:
            continue
        actual = int(base["bucket"].nunique())
        for horizon in FORWARD_HORIZONS:
            for bucket, group in base.groupby("bucket", sort=True):
                values = group[f"fwd_ret_{horizon}d"].dropna()
                rows.append(
                    {
                        "variable": spec.variable,
                        "economic_block": spec.economic_block,
                        "transformation": spec.transformation,
                        "frequency": spec.frequency,
                        "bucket": int(bucket),
                        "bucket_count": actual,
                        "horizon_days": horizon,
                        "N": int(len(values)),
                        "median_forward_return": values.median(),
                        "positive_rate": values.gt(0).mean(),
                        "p10": values.quantile(0.10),
                        "p90": values.quantile(0.90),
                    }
                )
    output = pd.DataFrame(rows)
    if output.empty:
        return output
    return output.sort_values(["variable", "transformation", "horizon_days", "bucket"]).reset_index(drop=True)


def _regression_fit(data: pd.DataFrame, y_column: str, include_regime: bool, horizon: int, non_overlapping: bool) -> dict[str, Any]:
    columns = ["x", y_column] + (["regime"] if include_regime else [])
    valid = data[columns].dropna().copy()
    if non_overlapping:
        valid = valid.iloc[::horizon].copy()
    if len(valid) < 20 or valid["x"].std(ddof=0) == 0:
        return {"N": len(valid), "coefficient_per_1sd": np.nan, "standard_error": np.nan, "t_stat": np.nan, "p_value": np.nan, "r_squared": np.nan}
    valid["x_z"] = (valid["x"] - valid["x"].mean()) / valid["x"].std(ddof=0)
    design = pd.DataFrame({"x_z": valid["x_z"]}, index=valid.index)
    if include_regime:
        dummies = pd.get_dummies(valid["regime"], prefix="regime", drop_first=True, dtype=float)
        design = pd.concat([design, dummies], axis=1)
    design = sm.add_constant(design.astype(float), has_constant="add")
    model = sm.OLS(valid[y_column].astype(float), design, missing="drop")
    if non_overlapping:
        fitted = model.fit(cov_type="HC1")
    else:
        fitted = model.fit(cov_type="HAC", cov_kwds={"maxlags": max(1, horizon - 1)})
    return {
        "N": int(fitted.nobs),
        "coefficient_per_1sd": float(fitted.params["x_z"]),
        "standard_error": float(fitted.bse["x_z"]),
        "t_stat": float(fitted.tvalues["x_z"]),
        "p_value": float(fitted.pvalues["x_z"]),
        "r_squared": float(fitted.rsquared),
    }


def run_regressions(
    daily_signals: pd.DataFrame,
    monthly_signals: pd.DataFrame,
    specs: list[VariableSpec],
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    core = [item for item in specs if item.core_bucket]
    for spec in core:
        source = (daily_signals if spec.frequency == "daily" else monthly_signals).copy()
        source["x"] = source[spec.column]
        for horizon in FORWARD_HORIZONS:
            for include_regime in (False, True):
                for non_overlapping in (False, True):
                    metrics = _regression_fit(source, f"fwd_ret_{horizon}d", include_regime, horizon, non_overlapping)
                    rows.append(
                        {
                            "variable": spec.variable,
                            "economic_block": spec.economic_block,
                            "transformation": spec.transformation,
                            "frequency": spec.frequency,
                            "horizon_days": horizon,
                            "model": "macro_plus_regime_dummies" if include_regime else "macro_only",
                            "sample": "non_overlapping" if non_overlapping else "overlapping",
                            "covariance": "HC1" if non_overlapping else f"HAC_Newey_West_maxlags_{max(1, horizon - 1)}",
                            **metrics,
                        }
                    )
    output = pd.DataFrame(rows)
    output["q_value"] = output.groupby(["model", "sample", "horizon_days"], group_keys=False)["p_value"].apply(benjamini_hochberg)
    return output.sort_values(["variable", "transformation", "horizon_days", "model", "sample"]).reset_index(drop=True)


def run_rolling_stability(
    daily_signals: pd.DataFrame,
    specs: list[VariableSpec],
    *,
    window: int = 756,
    minimum: int = 504,
    step: int = 21,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for spec in [item for item in specs if item.rolling_stability]:
        for horizon in FORWARD_HORIZONS:
            base = daily_signals[["date", spec.column, f"fwd_ret_{horizon}d"]].dropna().reset_index(drop=True)
            full = correlation_metrics(base[spec.column], base[f"fwd_ret_{horizon}d"])["spearman_rho"]
            effects: list[float] = []
            window_rows: list[tuple[pd.Timestamp, pd.Timestamp, float, int]] = []
            for end in range(minimum, len(base) + 1, step):
                start = max(0, end - window)
                sample = base.iloc[start:end]
                if len(sample) < minimum:
                    continue
                metric = correlation_metrics(sample[spec.column], sample[f"fwd_ret_{horizon}d"])
                rho = float(metric["spearman_rho"])
                if np.isnan(rho):
                    continue
                effects.append(rho)
                window_rows.append((sample.iloc[0]["date"], sample.iloc[-1]["date"], rho, int(metric["N"])))
            same_sign = float(np.mean(np.sign(effects) == np.sign(full))) if effects and not np.isnan(full) else np.nan
            label = "relatively_stable" if same_sign >= 0.70 else ("mixed" if same_sign >= 0.60 else "unstable")
            for start_date, end_date, rho, n_obs in window_rows:
                rows.append(
                    {
                        "variable": spec.variable,
                        "economic_block": spec.economic_block,
                        "transformation": spec.transformation,
                        "horizon_days": horizon,
                        "window_start": start_date,
                        "window_end": end_date,
                        "window_N": n_obs,
                        "rolling_spearman": rho,
                        "full_sample_spearman": full,
                        "median_rolling_effect": np.median(effects) if effects else np.nan,
                        "same_sign_percentage": same_sign,
                        "minimum_effect": np.min(effects) if effects else np.nan,
                        "maximum_effect": np.max(effects) if effects else np.nan,
                        "valid_windows": len(effects),
                        "stability_label": label,
                    }
                )
    return pd.DataFrame(rows).sort_values(["variable", "transformation", "horizon_days", "window_end"]).reset_index(drop=True)


def validate_historical_cutoff(*frames: pd.DataFrame) -> None:
    for frame in frames:
        if frame.empty:
            continue
        date_column = "date" if "date" in frame.columns else "signal_date"
        maximum = pd.to_datetime(frame[date_column], errors="coerce").max()
        if maximum > HISTORICAL_END:
            raise ValueError(f"Historical relationship selection includes OOS date {maximum.date()}.")


def validate_evidence_output(frame: pd.DataFrame) -> None:
    missing = REQUIRED_EVIDENCE_COLUMNS.difference(frame.columns)
    if missing:
        raise ValueError(f"Evidence table missing columns: {sorted(missing)}")
