"""Prompt 3 Natural Gas audit, technical, mapping, and risk utilities.

The fixed historical reference is 2009-11-01 through 2025-12-31.  Current
observations may be mapped into that reference but never alter its thresholds.
Continuous and actual-contract price series are kept explicitly separate.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np
import pandas as pd
from scipy import stats

from src.analysis.ng_fundamentals import benjamini_hochberg


HISTORICAL_START = pd.Timestamp("2009-11-01")
HISTORICAL_END = pd.Timestamp("2025-12-31")
FORWARD_HORIZONS = (5, 10, 20)
MIN_INTERACTION_N = 20
STANDARD_NG_MULTIPLIER = 10_000
STANDARD_NG_TICK_SIZE = 0.001
STANDARD_NG_TICK_VALUE = 10.0
MICRO_NG_MULTIPLIER = 1_000
MICRO_NG_TICK_VALUE = 1.0

REQUIRED_SIGNAL_COLUMNS = {
    "layer", "signal", "current_value", "state", "direction", "evidence_strength",
    "historical_sample", "historical_percentile", "freshness", "source",
    "relationship_to_other_layers", "limitations", "confidence",
}
REQUIRED_SCENARIO_COLUMNS = {
    "scenario", "fundamental_conditions", "storage_condition",
    "production_lng_condition", "curve_condition", "weather_condition",
    "technical_trigger", "catalysts", "invalidation",
}
REQUIRED_TRADE_COLUMNS = {
    "plan", "directional_bias", "setup_type", "preferred_contract",
    "current_contract_price", "trigger", "entry_zone", "technical_invalidation",
    "atr_buffer", "stop_price", "target_1", "target_2", "trailing_stop_logic",
    "risk_reward_t1", "risk_reward_t2", "expected_catalysts",
    "setup_cancellation_condition", "major_risks", "status",
}


@dataclass(frozen=True)
class ContractSpec:
    symbol: str
    delivery_month: pd.Timestamp
    expiry_date: pd.Timestamp


def fixed_reference_mask(dates: pd.Series) -> pd.Series:
    parsed = pd.to_datetime(dates, errors="coerce")
    return parsed.between(HISTORICAL_START, HISTORICAL_END)


def corrected_quantile_edges(
    values: pd.Series,
    dates: pd.Series,
    buckets: int = 5,
) -> np.ndarray:
    """Quantile edges selected strictly inside the fixed historical window."""

    numeric = pd.to_numeric(values, errors="coerce")
    reference = numeric[fixed_reference_mask(dates)].dropna()
    if reference.nunique() < buckets:
        return np.array([], dtype=float)
    edges = np.unique(reference.quantile(np.linspace(0.0, 1.0, buckets + 1)).to_numpy())
    if len(edges) != buckets + 1:
        return np.array([], dtype=float)
    edges[0], edges[-1] = -np.inf, np.inf
    return edges.astype(float)


def apply_quantile_edges(values: pd.Series, edges: np.ndarray) -> pd.Series:
    if len(edges) < 3:
        return pd.Series(pd.NA, index=values.index, dtype="object")
    labels = [f"Q{index + 1}" for index in range(len(edges) - 1)]
    return pd.cut(
        pd.to_numeric(values, errors="coerce"),
        bins=edges,
        labels=labels,
        include_lowest=True,
    ).astype("object")


def fixed_empirical_percentile(value: float, values: pd.Series, dates: pd.Series) -> float:
    reference = pd.to_numeric(values[fixed_reference_mask(dates)], errors="coerce").dropna()
    if reference.empty or pd.isna(value):
        return np.nan
    return float(reference.le(float(value)).mean())


def bucket_monotonicity(frame: pd.DataFrame, bucket_column: str, return_column: str) -> str:
    medians = frame.dropna(subset=[bucket_column, return_column]).groupby(
        bucket_column, observed=True
    )[return_column].median()
    if len(medians) < 3:
        return "not_evaluated"
    ordering = pd.Series(np.arange(len(medians)), index=medians.index)
    rho = ordering.corr(medians, method="spearman")
    if pd.notna(rho) and rho >= 0.7:
        return "broadly_increasing"
    if pd.notna(rho) and rho <= -0.7:
        return "broadly_decreasing"
    return "mixed_or_non_monotonic"


def curve_roll_audit(curve: pd.DataFrame, targets: pd.DataFrame) -> pd.DataFrame:
    """Re-test Prompt 2 curve evidence under Prompt 1 roll exclusions."""

    frame = curve.copy()
    frame["entry_date"] = pd.to_datetime(frame["entry_date"], errors="coerce")
    target = targets.copy()
    target["date"] = pd.to_datetime(target["date"], errors="coerce")
    flag_columns = ["date"]
    for horizon in FORWARD_HORIZONS:
        flag_columns.extend(
            [
                f"return_roll_suspect_{horizon}d",
                f"volume_roll_suspect_{horizon}d",
            ]
        )
    merged = frame.merge(target[flag_columns], left_on="entry_date", right_on="date", how="left")
    merged = merged.loc[fixed_reference_mask(merged["entry_date"])].copy()
    rows: list[dict[str, object]] = []
    samples = (
        "ALL",
        "EXCLUDE_RETURN_ROLL_SUSPECTS",
        "EXCLUDE_RETURN_OR_VOLUME_ROLL_SUSPECTS",
    )
    for variable in ("c2_minus_c1", "c4_minus_c1"):
        edges = corrected_quantile_edges(merged[variable], merged["entry_date"], 5)
        merged[variable + "_bucket"] = apply_quantile_edges(merged[variable], edges)
        for horizon in FORWARD_HORIZONS:
            for sample in samples:
                selected = merged.copy()
                return_flag = selected[f"return_roll_suspect_{horizon}d"].fillna(False).astype(bool)
                volume_flag = selected[f"volume_roll_suspect_{horizon}d"].fillna(False).astype(bool)
                if sample == "EXCLUDE_RETURN_ROLL_SUSPECTS":
                    selected = selected.loc[~return_flag]
                elif sample == "EXCLUDE_RETURN_OR_VOLUME_ROLL_SUSPECTS":
                    selected = selected.loc[~(return_flag | volume_flag)]
                valid = selected[["entry_date", variable, variable + "_bucket", f"fwd_ret_{horizon}d"]].dropna()
                x = valid[variable]
                y = valid[f"fwd_ret_{horizon}d"]
                if len(valid) >= 20 and x.nunique() > 1:
                    spearman = stats.spearmanr(x, y)
                    effect = y.cov(x) / x.var(ddof=1) * x.std(ddof=1)
                    rho, p_value = float(spearman.statistic), float(spearman.pvalue)
                else:
                    effect = rho = p_value = np.nan
                midpoint = HISTORICAL_START + (HISTORICAL_END - HISTORICAL_START) / 2
                split_signs = []
                for part in (valid.loc[valid["entry_date"].le(midpoint)], valid.loc[valid["entry_date"].gt(midpoint)]):
                    if len(part) >= 20 and part[variable].nunique() > 1:
                        split_signs.append(np.sign(stats.spearmanr(part[variable], part[f"fwd_ret_{horizon}d"]).statistic))
                rows.append(
                    {
                        "audit_family": "curve_roll_sensitivity",
                        "finding": variable,
                        "sample": sample,
                        "horizon_days": horizon,
                        "n": len(valid),
                        "spearman_rho": rho,
                        "raw_p": p_value,
                        "effect_per_1sd": effect,
                        "bucket_monotonicity": bucket_monotonicity(valid, variable + "_bucket", f"fwd_ret_{horizon}d"),
                        "split_sample_stability": "stable_direction" if len(split_signs) == 2 and split_signs[0] == split_signs[1] else "mixed_or_unavailable",
                    }
                )
    output = pd.DataFrame(rows)
    output["fdr_q"] = np.nan
    for (_, sample, horizon), indices in output.groupby(
        ["audit_family", "sample", "horizon_days"]
    ).groups.items():
        output.loc[indices, "fdr_q"] = benjamini_hochberg(output.loc[indices, "raw_p"])
    return output


def interaction_robustness(
    frame: pd.DataFrame,
    interaction: str,
    cell_columns: list[str],
    random_seed: int = 20261001,
    resamples: int = 500,
) -> pd.DataFrame:
    """Permutation/FDR and bootstrap robustness for predefined interaction cells."""

    rng = np.random.default_rng(random_seed)
    data = frame.loc[fixed_reference_mask(frame["release_date"])].copy()
    rows: list[dict[str, object]] = []
    for horizon in FORWARD_HORIZONS:
        return_column = f"fwd_ret_{horizon}d"
        population = pd.to_numeric(data[return_column], errors="coerce").dropna().to_numpy()
        unconditional = float(np.median(population)) if len(population) else np.nan
        for keys, group in data.dropna(subset=cell_columns).groupby(cell_columns, observed=True):
            values = pd.to_numeric(group[return_column], errors="coerce").dropna().to_numpy()
            key_values = keys if isinstance(keys, tuple) else (keys,)
            definition = " | ".join(
                f"{column}={value}" for column, value in zip(cell_columns, key_values)
            )
            difference = float(np.median(values) - unconditional) if len(values) else np.nan
            if len(values) >= MIN_INTERACTION_N and len(population) >= len(values):
                boot_differences = []
                for _ in range(resamples):
                    cell_draw = rng.choice(values, size=len(values), replace=True)
                    population_draw = rng.choice(population, size=len(population), replace=True)
                    boot_differences.append(np.median(cell_draw) - np.median(population_draw))
                ci_low, ci_high = np.quantile(boot_differences, [0.025, 0.975])
                null_differences = [
                    np.median(rng.choice(population, size=len(values), replace=False)) - unconditional
                    for _ in range(resamples)
                ]
                permutation_p = (1 + np.sum(np.abs(null_differences) >= abs(difference))) / (resamples + 1)
            else:
                ci_low = ci_high = permutation_p = np.nan
            rows.append(
                {
                    "interaction": interaction,
                    "cell_definition": definition,
                    "horizon_days": horizon,
                    "n": len(values),
                    "median_forward_return": float(np.median(values)) if len(values) else np.nan,
                    "positive_rate": float(np.mean(values > 0)) if len(values) else np.nan,
                    "unconditional_median": unconditional,
                    "median_difference": difference,
                    "bootstrap_ci_low": ci_low,
                    "bootstrap_ci_high": ci_high,
                    "permutation_p": permutation_p,
                    "minimum_n_met": len(values) >= MIN_INTERACTION_N,
                }
            )
    output = pd.DataFrame(rows)
    output["fdr_q"] = np.nan
    for horizon, indices in output.groupby("horizon_days").groups.items():
        output.loc[indices, "fdr_q"] = benjamini_hochberg(output.loc[indices, "permutation_p"])
    ci_excludes_zero = output["bootstrap_ci_low"].gt(0) | output["bootstrap_ci_high"].lt(0)
    output["robustness_status"] = np.select(
        [
            ~output["minimum_n_met"],
            output["fdr_q"].le(0.10) & ci_excludes_zero,
            output["fdr_q"].le(0.20) | ci_excludes_zero,
        ],
        ["insufficient", "supported", "exploratory"],
        default="unstable",
    )
    return output


def seasonality_year_sensitivity(targets: pd.DataFrame) -> pd.DataFrame:
    data = targets.copy()
    data["date"] = pd.to_datetime(data["date"], errors="coerce")
    data = data.loc[fixed_reference_mask(data["date"])].copy()
    data["calendar_month"] = data["date"].dt.month
    data["calendar_year"] = data["date"].dt.year
    rows: list[dict[str, object]] = []
    for month, month_group in data.groupby("calendar_month"):
        for horizon in FORWARD_HORIZONS:
            return_column = f"fwd_ret_{horizon}d"
            complete = month_group.dropna(
                subset=[return_column, f"max_upside_{horizon}d", f"max_downside_{horizon}d"]
            )
            year_medians = complete.groupby("calendar_year")[return_column].median()
            rows.append(
                {
                    "calendar_month": month,
                    "horizon_days": horizon,
                    "daily_start_point_n": len(complete),
                    "distinct_years": int(complete["calendar_year"].nunique()),
                    "median_forward_return": complete[return_column].median(),
                    "positive_rate": complete[return_column].gt(0).mean(),
                    "p10": complete[return_column].quantile(0.10),
                    "p90": complete[return_column].quantile(0.90),
                    "median_max_upside": complete[f"max_upside_{horizon}d"].median(),
                    "median_max_downside": complete[f"max_downside_{horizon}d"].median(),
                    "year_level_median": year_medians.median(),
                    "positive_year_rate": year_medians.gt(0).mean(),
                    "independence_warning": "Daily starts have overlapping forward paths; distinct years are the episode sensitivity unit.",
                }
            )
    return pd.DataFrame(rows)


def calculate_technical_indicators(prices: pd.DataFrame) -> pd.DataFrame:
    required = {"date", "Open", "High", "Low", "Close", "Volume"}
    missing = required.difference(prices.columns)
    if missing:
        raise ValueError(f"Technical input missing columns: {sorted(missing)}")
    output = prices.copy()
    output["date"] = pd.to_datetime(output["date"], errors="coerce")
    for column in required.difference({"date"}):
        output[column] = pd.to_numeric(output[column], errors="coerce")
    output = output.dropna(subset=["date", "High", "Low", "Close"]).sort_values("date")
    output = output.drop_duplicates("date", keep="last").reset_index(drop=True)
    close = output["Close"]
    for window in (5, 20, 60, 120, 200):
        output[f"MA{window}"] = close.rolling(window, min_periods=window).mean()
    delta = close.diff()
    average_gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    average_loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    relative_strength = average_gain / average_loss.replace(0, np.nan)
    output["RSI14"] = 100.0 - 100.0 / (1.0 + relative_strength)
    output.loc[average_loss.eq(0) & average_gain.gt(0), "RSI14"] = 100.0
    output.loc[average_loss.eq(0) & average_gain.eq(0), "RSI14"] = 50.0
    output["EMA12"] = close.ewm(span=12, adjust=False, min_periods=12).mean()
    output["EMA26"] = close.ewm(span=26, adjust=False, min_periods=26).mean()
    output["MACD"] = output["EMA12"] - output["EMA26"]
    output["MACD_signal"] = output["MACD"].ewm(span=9, adjust=False, min_periods=9).mean()
    output["MACD_histogram"] = output["MACD"] - output["MACD_signal"]
    output["BB_middle"] = close.rolling(20, min_periods=20).mean()
    bb_std = close.rolling(20, min_periods=20).std(ddof=1)
    output["BB_upper"] = output["BB_middle"] + 2.0 * bb_std
    output["BB_lower"] = output["BB_middle"] - 2.0 * bb_std
    output["BB_width"] = (output["BB_upper"] - output["BB_lower"]) / output["BB_middle"]
    previous_close = close.shift(1)
    true_range = pd.concat(
        [
            output["High"] - output["Low"],
            (output["High"] - previous_close).abs(),
            (output["Low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    output["true_range"] = true_range
    output["ATR14"] = true_range.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    for window, label in ((20, "20D"), (60, "60D"), (252, "52W")):
        output[f"high_{label}"] = output["High"].rolling(window, min_periods=window).max()
        output[f"low_{label}"] = output["Low"].rolling(window, min_periods=window).min()
    output["distance_from_52w_high"] = close / output["high_52W"] - 1.0
    output["distance_from_52w_low"] = close / output["low_52W"] - 1.0
    output["realized_vol_20d"] = np.log(close.where(close.gt(0))).diff().rolling(20).std(ddof=1) * np.sqrt(252.0)
    return output


def resample_weekly(prices: pd.DataFrame) -> pd.DataFrame:
    frame = prices.copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame.dropna(subset=["date"]).set_index("date").sort_index()
    weekly = frame.resample("W-FRI").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
    ).dropna(subset=["Close"])
    return weekly.reset_index()


def contract_expiry(delivery_month: pd.Timestamp) -> pd.Timestamp:
    """Three business days before the first calendar day of delivery month."""

    first = pd.Timestamp(delivery_month).to_period("M").to_timestamp()
    return first - pd.offsets.BDay(3)


def determine_active_contract(curve: pd.DataFrame, as_of: pd.Timestamp) -> pd.Series:
    required = {"symbol", "delivery_month", "expiry_date", "price", "volume"}
    missing = required.difference(curve.columns)
    if missing:
        raise ValueError(f"Curve missing active-contract fields: {sorted(missing)}")
    candidates = curve.copy()
    candidates["delivery_month"] = pd.to_datetime(candidates["delivery_month"])
    candidates["expiry_date"] = pd.to_datetime(candidates["expiry_date"])
    candidates["price"] = pd.to_numeric(candidates["price"], errors="coerce")
    candidates["volume"] = pd.to_numeric(candidates["volume"], errors="coerce").fillna(0)
    candidates = candidates.loc[
        candidates["expiry_date"].ge(pd.Timestamp(as_of).normalize()) & candidates["price"].notna()
    ].sort_values("delivery_month")
    positive_volume = candidates.loc[candidates["volume"].gt(0)]
    selected = positive_volume.iloc[0] if not positive_volume.empty else candidates.iloc[0]
    return selected


def identify_support_resistance(indicators: pd.DataFrame) -> pd.DataFrame:
    data = indicators.dropna(subset=["date", "High", "Low", "Close"]).copy()
    high = data["High"]
    low = data["Low"]
    confirmed_high = high.eq(high.rolling(11, center=True).max())
    confirmed_low = low.eq(low.rolling(11, center=True).min())
    # Ignore the last five rows because centered extrema are not yet confirmed.
    confirmed_high.iloc[-5:] = False
    confirmed_low.iloc[-5:] = False
    current = float(data["Close"].iloc[-1])
    atr = float(data["ATR14"].iloc[-1])
    recent = data.tail(504)
    highs = data.loc[confirmed_high & data.index.isin(recent.index), ["date", "High"]]
    lows = data.loc[confirmed_low & data.index.isin(recent.index), ["date", "Low"]]
    resistance_candidates = highs.loc[highs["High"].gt(current)].sort_values("High")
    support_candidates = lows.loc[lows["Low"].lt(current)].sort_values("Low", ascending=False)
    resistance = (
        float(resistance_candidates.iloc[0]["High"])
        if not resistance_candidates.empty
        else float(data["High"].shift(1).rolling(60).max().iloc[-1])
    )
    support = (
        float(support_candidates.iloc[0]["Low"])
        if not support_candidates.empty
        else float(data["Low"].shift(1).rolling(60).min().iloc[-1])
    )
    x = np.arange(min(60, len(data)))
    trend_values = data["Close"].tail(len(x)).to_numpy()
    slope, intercept = np.polyfit(x, trend_values, 1)
    trendline = float(intercept + slope * (len(x) - 1))
    rows = [
        ("horizontal_support", support, "nearest confirmed swing low below current price"),
        ("horizontal_resistance", resistance, "nearest confirmed swing high above current price"),
        ("breakout_level", float(data["High"].shift(1).rolling(20).max().iloc[-1]), "prior 20-session high"),
        ("breakdown_level", float(data["Low"].shift(1).rolling(20).min().iloc[-1]), "prior 20-session low"),
        ("dominant_range_high", float(data["High"].shift(1).rolling(60).max().iloc[-1]), "prior 60-session high"),
        ("dominant_range_low", float(data["Low"].shift(1).rolling(60).min().iloc[-1]), "prior 60-session low"),
        ("trendline_60d", trendline, f"OLS close trend over 60 sessions; slope={slope:.5f}"),
        ("current_price", current, "latest actual-contract daily close"),
        ("atr14", atr, "Wilder-style ATR(14)"),
    ]
    return pd.DataFrame(rows, columns=["level_type", "level", "method"])


def fibonacci_levels(indicators: pd.DataFrame) -> pd.DataFrame:
    data = indicators.dropna(subset=["date", "High", "Low"]).tail(252).copy()
    high_index = data["High"].idxmax()
    low_index = data["Low"].idxmin()
    swing_high = float(data.loc[high_index, "High"])
    swing_low = float(data.loc[low_index, "Low"])
    high_date = pd.Timestamp(data.loc[high_index, "date"])
    low_date = pd.Timestamp(data.loc[low_index, "date"])
    ratios = (0.236, 0.382, 0.500, 0.618, 0.786)
    direction = "upswing" if low_date < high_date else "downswing"
    rows = []
    for ratio in ratios:
        level = swing_high - ratio * (swing_high - swing_low) if direction == "upswing" else swing_low + ratio * (swing_high - swing_low)
        rows.append(
            {
                "swing_direction": direction,
                "swing_low": swing_low,
                "swing_low_date": low_date,
                "swing_high": swing_high,
                "swing_high_date": high_date,
                "retracement": ratio,
                "level": level,
                "lookback_sessions": len(data),
            }
        )
    return pd.DataFrame(rows)


def detect_candlestick_patterns(prices: pd.DataFrame) -> pd.DataFrame:
    data = prices.copy().sort_values("date").reset_index(drop=True)
    body = (data["Close"] - data["Open"]).abs()
    candle_range = (data["High"] - data["Low"]).replace(0, np.nan)
    upper_wick = data["High"] - data[["Open", "Close"]].max(axis=1)
    lower_wick = data[["Open", "Close"]].min(axis=1) - data["Low"]
    conditions = {
        "doji": body.le(0.10 * candle_range),
        "inside_day": data["High"].lt(data["High"].shift(1)) & data["Low"].gt(data["Low"].shift(1)),
        "outside_day": data["High"].gt(data["High"].shift(1)) & data["Low"].lt(data["Low"].shift(1)),
        "bullish_engulfing": data["Close"].gt(data["Open"]) & data["Close"].shift(1).lt(data["Open"].shift(1)) & data["Open"].le(data["Close"].shift(1)) & data["Close"].ge(data["Open"].shift(1)),
        "bearish_engulfing": data["Close"].lt(data["Open"]) & data["Close"].shift(1).gt(data["Open"].shift(1)) & data["Open"].ge(data["Close"].shift(1)) & data["Close"].le(data["Open"].shift(1)),
        "lower_rejection": lower_wick.ge(2 * body) & lower_wick.gt(upper_wick),
        "upper_rejection": upper_wick.ge(2 * body) & upper_wick.gt(lower_wick),
    }
    rows = []
    for pattern, condition in conditions.items():
        for index in data.index[condition.fillna(False)]:
            next_close = data.loc[index + 1, "Close"] if index + 1 < len(data) else np.nan
            if pattern in {"bullish_engulfing", "lower_rejection"}:
                confirmed = pd.notna(next_close) and next_close > data.loc[index, "Close"]
            elif pattern in {"bearish_engulfing", "upper_rejection"}:
                confirmed = pd.notna(next_close) and next_close < data.loc[index, "Close"]
            else:
                confirmed = pd.notna(next_close)
            rows.append(
                {
                    "date": data.loc[index, "date"],
                    "pattern": pattern,
                    "relevant_level": data.loc[index, "Close"],
                    "confirmed": bool(confirmed),
                    "rule": pattern.replace("_", " ") + " objective OHLC rule",
                }
            )
    return pd.DataFrame(rows)


def classify_technical_state(
    daily: pd.DataFrame,
    weekly: pd.DataFrame,
    levels: pd.DataFrame,
) -> pd.DataFrame:
    current = daily.iloc[-1]
    current_week = weekly.iloc[-1]
    level_map = levels.set_index("level_type")["level"]
    if current["Close"] > current["MA20"] > current["MA60"]:
        daily_trend = "bullish"
    elif current["Close"] < current["MA20"] < current["MA60"]:
        daily_trend = "bearish"
    else:
        daily_trend = "range"
    if current_week["Close"] > current_week["MA20"] > current_week["MA60"]:
        weekly_trend = "bullish"
    elif current_week["Close"] < current_week["MA20"] < current_week["MA60"]:
        weekly_trend = "bearish"
    else:
        weekly_trend = "range"
    if current["RSI14"] >= 70:
        momentum = "overbought"
    elif current["RSI14"] <= 30:
        momentum = "oversold"
    elif current["MACD_histogram"] > 0 and current["MACD_histogram"] > daily.iloc[-2]["MACD_histogram"]:
        momentum = "accelerating"
    elif current["MACD_histogram"] < daily.iloc[-2]["MACD_histogram"]:
        momentum = "decelerating"
    else:
        momentum = "neutral"
    width_reference = daily["BB_width"].tail(252).dropna()
    width_percentile = width_reference.le(current["BB_width"]).mean()
    volatility = "compression" if width_percentile <= 0.20 else "expansion" if width_percentile >= 0.80 else "normal"
    atr = current["ATR14"]
    if current["Close"] > level_map["breakout_level"]:
        location = "breakout"
    elif current["Close"] < level_map["breakdown_level"]:
        location = "breakdown"
    elif abs(current["Close"] - level_map["horizontal_support"]) <= 0.5 * atr:
        location = "support"
    elif abs(current["Close"] - level_map["horizontal_resistance"]) <= 0.5 * atr:
        location = "resistance"
    else:
        location = "mid-range"
    rows = [
        ("weekly_trend", weekly_trend, f"close={current_week['Close']:.3f}, MA20={current_week['MA20']:.3f}, MA60={current_week['MA60']:.3f}"),
        ("daily_trend", daily_trend, f"close={current['Close']:.3f}, MA20={current['MA20']:.3f}, MA60={current['MA60']:.3f}"),
        ("momentum", momentum, f"RSI14={current['RSI14']:.1f}, MACD histogram={current['MACD_histogram']:.4f}"),
        ("volatility", volatility, f"BB width historical percentile={width_percentile:.1%}, ATR14={atr:.3f}"),
        ("location", location, f"support={level_map['horizontal_support']:.3f}, resistance={level_map['horizontal_resistance']:.3f}"),
    ]
    return pd.DataFrame(rows, columns=["state_dimension", "state", "calculated_observation"])


def position_risk(
    entry: float,
    stop: float,
    target_1: float,
    target_2: float,
    multiplier: int = STANDARD_NG_MULTIPLIER,
) -> dict[str, float]:
    stop_distance = abs(float(entry) - float(stop))
    if stop_distance <= 0:
        raise ValueError("Stop distance must be positive")
    direction = 1.0 if target_1 > entry else -1.0
    reward_1 = direction * (target_1 - entry)
    reward_2 = direction * (target_2 - entry)
    if reward_1 <= 0 or reward_2 <= 0:
        raise ValueError("Targets must be favorable relative to entry")
    return {
        "stop_distance": stop_distance,
        "dollar_risk_per_contract": stop_distance * multiplier,
        "reward_distance_t1": reward_1,
        "reward_distance_t2": reward_2,
        "risk_reward_t1": reward_1 / stop_distance,
        "risk_reward_t2": reward_2 / stop_distance,
    }


def max_contracts(allowed_portfolio_dollar_risk: float, dollar_risk_per_contract: float) -> int:
    if allowed_portfolio_dollar_risk < 0 or dollar_risk_per_contract <= 0:
        raise ValueError("Risk inputs must be non-negative and per-contract risk positive")
    return int(np.floor(allowed_portfolio_dollar_risk / dollar_risk_per_contract))


def validate_required_columns(frame: pd.DataFrame, required: set[str], name: str) -> None:
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"{name} missing required columns: {sorted(missing)}")
