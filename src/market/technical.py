"""Provider-neutral technical and objective price-structure calculations.

The functions in this module are asset agnostic.  They describe completed bars;
they do not estimate forward returns, generate scores, or create trade levels.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd


BAR_METADATA_FIELDS = (
    "asset", "symbol", "contract", "timestamp", "provider", "source_role",
    "adjustment_method", "continuous_or_actual_contract", "freshness_status",
)
OHLCV_FIELDS = ("Open", "High", "Low", "Close", "Volume")
CANONICAL_MA_WINDOWS = (5, 20, 50, 100, 200)
SUPPORTED_INTERVALS = ("1m", "5m", "15m", "1h", "4h", "1D", "1W")


def _numeric(frame: pd.DataFrame, columns: Iterable[str]) -> pd.DataFrame:
    result = frame.copy()
    for column in columns:
        result[column] = pd.to_numeric(result[column], errors="coerce")
    return result


def normalize_bars(
    bars: pd.DataFrame,
    *,
    asset: str | None = None,
    symbol: str | None = None,
    contract: str | None = None,
    provider: str | None = None,
    source_role: str | None = None,
    adjustment_method: str | None = None,
    continuous_or_actual_contract: str | None = None,
    freshness_status: str | None = None,
    invalid_ohlc_policy: str = "RAISE",
) -> pd.DataFrame:
    """Return sorted bars satisfying the common technical input contract."""

    result = bars.copy()
    if "timestamp" not in result and "date" in result:
        result = result.rename(columns={"date": "timestamp"})
    missing = [column for column in ("timestamp", *OHLCV_FIELDS) if column not in result]
    if missing:
        raise ValueError(f"technical bars missing required fields: {missing}")
    result["timestamp"] = pd.to_datetime(result["timestamp"], errors="coerce", utc=True)
    result = _numeric(result, OHLCV_FIELDS)
    result = result.dropna(subset=["timestamp", "Open", "High", "Low", "Close"])
    result = result.sort_values("timestamp").drop_duplicates("timestamp", keep="last")
    defaults = {
        "asset": asset, "symbol": symbol, "contract": contract, "provider": provider,
        "source_role": source_role, "adjustment_method": adjustment_method,
        "continuous_or_actual_contract": continuous_or_actual_contract,
        "freshness_status": freshness_status,
    }
    for column, value in defaults.items():
        if column not in result:
            result[column] = value
        elif value is not None:
            result[column] = result[column].fillna(value)
    if result[list(OHLCV_FIELDS[:-1])].lt(0).any().any():
        raise ValueError("OHLC prices cannot be negative")
    invalid = (result["High"] < result[["Open", "Low", "Close"]].max(axis=1)) | (result["Low"] > result[["Open", "High", "Close"]].min(axis=1))
    invalid_count = int(invalid.sum())
    if invalid_count and invalid_ohlc_policy == "RAISE":
        raise ValueError("OHLC ordering violation")
    if invalid_count and invalid_ohlc_policy == "EXCLUDE_WITH_AUDIT":
        result = result.loc[~invalid].copy()
    elif invalid_count:
        raise ValueError(f"unsupported invalid_ohlc_policy: {invalid_ohlc_policy}")
    result = result.reset_index(drop=True)
    result.attrs["input_row_count"] = int(len(bars))
    result.attrs["excluded_invalid_ohlc_rows"] = invalid_count if invalid_ohlc_policy == "EXCLUDE_WITH_AUDIT" else 0
    result.attrs["invalid_ohlc_policy"] = invalid_ohlc_policy
    return result


def resample_bars(bars: pd.DataFrame, interval: str = "1W") -> pd.DataFrame:
    """Resample completed bars; weekly bars close on Friday."""

    if interval not in SUPPORTED_INTERVALS:
        raise ValueError(f"unsupported interval: {interval}")
    source = normalize_bars(bars)
    if interval == "1D":
        return source
    rules = {"1W": "W-FRI", "1m": "1min", "5m": "5min", "15m": "15min", "1h": "1h", "4h": "4h"}
    indexed = source.set_index("timestamp")
    values = indexed.resample(rules[interval], label="right", closed="right").agg({
        "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum",
    }).dropna(subset=["Open", "High", "Low", "Close"])
    for column in BAR_METADATA_FIELDS:
        if column != "timestamp":
            values[column] = indexed[column].resample(rules[interval], label="right", closed="right").last()
    return values.reset_index()


def _rsi(close: pd.Series, window: int = 14) -> pd.Series:
    change = close.diff()
    gain = change.clip(lower=0)
    loss = -change.clip(upper=0)
    average_gain = gain.ewm(alpha=1 / window, adjust=False, min_periods=window).mean()
    average_loss = loss.ewm(alpha=1 / window, adjust=False, min_periods=window).mean()
    relative_strength = average_gain / average_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + relative_strength))
    rsi = rsi.where(average_loss.ne(0), 100.0)
    return rsi.where(average_gain.ne(0) | average_loss.ne(0), 50.0)


def _atr(frame: pd.DataFrame, window: int = 14) -> pd.Series:
    previous_close = frame["Close"].shift(1)
    true_range = pd.concat([
        frame["High"] - frame["Low"],
        (frame["High"] - previous_close).abs(),
        (frame["Low"] - previous_close).abs(),
    ], axis=1).max(axis=1)
    return true_range.ewm(alpha=1 / window, adjust=False, min_periods=window).mean()


def calculate_indicators(
    bars: pd.DataFrame,
    *,
    annualization: int = 252,
    bollinger_std: float = 2.0,
    volume_window: int = 20,
) -> pd.DataFrame:
    """Calculate the preregistered cross-asset indicator set."""

    result = normalize_bars(bars)
    close = result["Close"]
    for window in CANONICAL_MA_WINDOWS:
        result[f"MA{window}"] = close.rolling(window, min_periods=window).mean()
        result[f"distance_to_MA{window}"] = close / result[f"MA{window}"] - 1
    result["EMA12"] = close.ewm(span=12, adjust=False, min_periods=12).mean()
    result["EMA26"] = close.ewm(span=26, adjust=False, min_periods=26).mean()
    result["MACD"] = result["EMA12"] - result["EMA26"]
    result["MACD_signal"] = result["MACD"].ewm(span=9, adjust=False, min_periods=9).mean()
    result["MACD_histogram"] = result["MACD"] - result["MACD_signal"]
    result["RSI14"] = _rsi(close, 14)
    result["RSI14_change"] = result["RSI14"].diff()
    result["BB_middle"] = close.rolling(20, min_periods=20).mean()
    bb_std = close.rolling(20, min_periods=20).std(ddof=0)
    result["BB_upper"] = result["BB_middle"] + bollinger_std * bb_std
    result["BB_lower"] = result["BB_middle"] - bollinger_std * bb_std
    result["BB_width"] = (result["BB_upper"] - result["BB_lower"]) / result["BB_middle"]
    result["BB_percent_b"] = (close - result["BB_lower"]) / (result["BB_upper"] - result["BB_lower"]).replace(0, np.nan)
    result["ATR14"] = _atr(result, 14)
    result["ATR_pct"] = result["ATR14"] / close
    log_return = np.log(close / close.shift(1))
    result["realized_vol_20d"] = log_return.rolling(20, min_periods=20).std(ddof=1) * np.sqrt(annualization)
    result["realized_vol_60d"] = log_return.rolling(60, min_periods=60).std(ddof=1) * np.sqrt(annualization)
    result[f"average_volume_{volume_window}"] = result["Volume"].rolling(volume_window, min_periods=volume_window).mean()
    result["relative_volume"] = result["Volume"] / result[f"average_volume_{volume_window}"].replace(0, np.nan)
    price_direction = np.sign(close.diff())
    volume_direction = np.sign(result["Volume"] - result[f"average_volume_{volume_window}"])
    result["price_volume_confirmation"] = np.select(
        [(price_direction > 0) & (volume_direction > 0), (price_direction < 0) & (volume_direction > 0)],
        ["RISING_PRICE_HIGH_VOLUME", "FALLING_PRICE_HIGH_VOLUME"],
        default="NO_HIGH_VOLUME_CONFIRMATION",
    )
    return result


def detect_candlesticks(bars: pd.DataFrame, *, doji_body_ratio: float = 0.10, shadow_body_ratio: float = 2.0) -> pd.DataFrame:
    """Detect a small deterministic candlestick set without predictive claims."""

    result = normalize_bars(bars)[["timestamp", "Open", "High", "Low", "Close"]].copy()
    body = (result["Close"] - result["Open"]).abs()
    candle_range = (result["High"] - result["Low"]).replace(0, np.nan)
    upper = result["High"] - result[["Open", "Close"]].max(axis=1)
    lower = result[["Open", "Close"]].min(axis=1) - result["Low"]
    effective_body = body.where(body.gt(0), candle_range * doji_body_ratio)
    bull = result["Close"] > result["Open"]
    bear = result["Close"] < result["Open"]
    result["doji"] = body.le(doji_body_ratio * candle_range).fillna(False)
    long_lower = lower.ge(shadow_body_ratio * effective_body) & upper.le(effective_body)
    long_upper = upper.ge(shadow_body_ratio * effective_body) & lower.le(effective_body)
    result["hammer"] = (long_lower & bull).fillna(False)
    result["inverted_hammer"] = (long_upper & bull).fillna(False)
    result["shooting_star"] = (long_upper & bear).fillna(False)
    previous_bull = bull.shift(1, fill_value=False)
    previous_bear = bear.shift(1, fill_value=False)
    result["bullish_engulfing"] = (
        previous_bear & bull & result["Open"].le(result["Close"].shift(1)) & result["Close"].ge(result["Open"].shift(1))
    ).fillna(False)
    result["bearish_engulfing"] = (
        previous_bull & bear & result["Open"].ge(result["Close"].shift(1)) & result["Close"].le(result["Open"].shift(1))
    ).fillna(False)
    return result


def confirmed_swings(bars: pd.DataFrame, *, left_bars: int = 3, right_bars: int = 3) -> pd.DataFrame:
    """Return pivots with the first date on which each pivot becomes knowable."""

    frame = normalize_bars(bars)
    records: list[dict[str, Any]] = []
    for position in range(left_bars, len(frame) - right_bars):
        window = frame.iloc[position - left_bars: position + right_bars + 1]
        row = frame.iloc[position]
        confirmation = frame.iloc[position + right_bars]["timestamp"]
        if row["High"] == window["High"].max() and int(window["High"].eq(row["High"]).sum()) == 1:
            records.append({"pivot_type": "SWING_HIGH", "pivot_date": row["timestamp"], "confirmation_date": confirmation, "price": row["High"], "left_bars": left_bars, "right_bars": right_bars})
        if row["Low"] == window["Low"].min() and int(window["Low"].eq(row["Low"]).sum()) == 1:
            records.append({"pivot_type": "SWING_LOW", "pivot_date": row["timestamp"], "confirmation_date": confirmation, "price": row["Low"], "left_bars": left_bars, "right_bars": right_bars})
    columns = ["pivot_type", "pivot_date", "confirmation_date", "price", "left_bars", "right_bars"]
    return pd.DataFrame(records, columns=columns).sort_values("confirmation_date").reset_index(drop=True) if records else pd.DataFrame(columns=columns)


def support_resistance_candidates(swings: pd.DataFrame, *, as_of: Any, maximum_each: int = 5) -> pd.DataFrame:
    """Expose only pivots confirmed by ``as_of`` as objective candidates."""

    cutoff = pd.Timestamp(as_of)
    if cutoff.tzinfo is None:
        cutoff = cutoff.tz_localize("UTC")
    valid = swings.loc[pd.to_datetime(swings["confirmation_date"], utc=True).le(cutoff)].copy()
    valid["structure_type"] = valid["pivot_type"].map({"SWING_LOW": "SUPPORT_CANDIDATE", "SWING_HIGH": "RESISTANCE_CANDIDATE"})
    parts = [group.tail(maximum_each) for _, group in valid.groupby("structure_type", sort=False)]
    return pd.concat(parts, ignore_index=True) if parts else valid.assign(structure_type=pd.Series(dtype=str))


def classify_technical_states(indicators: pd.DataFrame, config: Mapping[str, Any] | None = None) -> pd.DataFrame:
    """Add descriptive trend, breakout, range, and volatility states."""

    settings = dict(config or {})
    range_atr_multiple = float(settings.get("range_atr_multiple", 2.0))
    low_vol_ratio = float(settings.get("low_vol_ratio", 0.75))
    high_vol_ratio = float(settings.get("high_vol_ratio", 1.25))
    result = indicators.copy()
    close = result["Close"]
    ma50_slope = result["MA50"].diff(5)
    up = close.gt(result["MA50"]) & result["MA50"].gt(result["MA200"]) & ma50_slope.gt(0)
    down = close.lt(result["MA50"]) & result["MA50"].lt(result["MA200"]) & ma50_slope.lt(0)
    near_ma = (close - result["MA50"]).abs().le(range_atr_multiple * result["ATR14"])
    result["trend_state"] = np.select([up, down, near_ma], ["TREND_UP", "TREND_DOWN", "RANGE"], default="TRANSITION")
    result.loc[result[["MA50", "MA200", "ATR14"]].isna().any(axis=1), "trend_state"] = "UNKNOWN"
    prior_high = result["High"].rolling(20, min_periods=20).max().shift(1)
    prior_low = result["Low"].rolling(20, min_periods=20).min().shift(1)
    result["breakout_state"] = np.select([close.gt(prior_high), close.lt(prior_low)], ["BREAKOUT_20D", "BREAKDOWN_20D"], default="NO_BREAK")
    result["rolling_high_20d"] = result["High"].rolling(20, min_periods=20).max()
    result["rolling_low_20d"] = result["Low"].rolling(20, min_periods=20).min()
    result["rolling_high_252d"] = result["High"].rolling(252, min_periods=200).max()
    result["rolling_low_252d"] = result["Low"].rolling(252, min_periods=200).min()
    result["distance_to_20d_high"] = close / result["rolling_high_20d"] - 1
    result["distance_to_20d_low"] = close / result["rolling_low_20d"] - 1
    result["distance_to_52w_high"] = close / result["rolling_high_252d"] - 1
    result["distance_to_52w_low"] = close / result["rolling_low_252d"] - 1
    width = (result["rolling_high_20d"] - result["rolling_low_20d"]) / close
    result["range_state"] = np.where(width.le(settings.get("range_width_threshold", 0.10)), "COMPACT_RANGE", "WIDE_RANGE")
    result.loc[width.isna(), "range_state"] = "UNKNOWN"
    median_vol = result["realized_vol_20d"].rolling(252, min_periods=60).median()
    ratio = result["realized_vol_20d"] / median_vol
    result["volatility_state"] = np.select([ratio.lt(low_vol_ratio), ratio.gt(high_vol_ratio)], ["LOW", "HIGH"], default="NORMAL")
    result.loc[ratio.isna(), "volatility_state"] = "UNKNOWN"
    bb_median = result["BB_width"].rolling(252, min_periods=60).median()
    result["compression_expansion_state"] = np.select(
        [result["BB_width"].lt(bb_median * 0.75), result["BB_width"].gt(bb_median * 1.25)],
        ["COMPRESSION", "EXPANSION"], default="NORMAL",
    )
    result.loc[bb_median.isna(), "compression_expansion_state"] = "UNKNOWN"
    result["MA_ordering"] = np.select(
        [result["MA20"].gt(result["MA50"]) & result["MA50"].gt(result["MA200"]), result["MA20"].lt(result["MA50"]) & result["MA50"].lt(result["MA200"])],
        ["MA20_GT_MA50_GT_MA200", "MA20_LT_MA50_LT_MA200"], default="MIXED",
    )
    return result


def fibonacci_retracements(first_anchor: Mapping[str, Any], second_anchor: Mapping[str, Any]) -> dict[str, Any]:
    """Calculate levels from two explicitly identified anchor swings."""

    first_price, second_price = float(first_anchor["price"]), float(second_anchor["price"])
    low, high = min(first_price, second_price), max(first_price, second_price)
    direction = "UP_SWING" if second_price > first_price else "DOWN_SWING"
    distance = high - low
    levels = {}
    for ratio in (0.236, 0.382, 0.5, 0.618, 0.786):
        level = high - ratio * distance if direction == "UP_SWING" else low + ratio * distance
        levels[f"fib_{ratio:.3f}"] = level
    return {
        "anchor_method": "EXPLICIT_CONFIRMED_SWINGS",
        "first_anchor_date": str(first_anchor["pivot_date"]), "first_anchor_price": first_price,
        "first_anchor_confirmation_date": str(first_anchor.get("confirmation_date")),
        "second_anchor_date": str(second_anchor["pivot_date"]), "second_anchor_price": second_price,
        "second_anchor_confirmation_date": str(second_anchor.get("confirmation_date")),
        "known_from": str(second_anchor.get("confirmation_date")),
        "direction": direction, **levels,
    }


def objective_fibonacci(swings: pd.DataFrame, *, as_of: Any) -> dict[str, Any]:
    valid = support_resistance_candidates(swings, as_of=as_of, maximum_each=100).sort_values("pivot_date")
    if len(valid) < 2:
        return {"status": "INSUFFICIENT_CONFIRMED_SWINGS", "anchor_method": "OBJECTIVE_LATEST_CONFIRMED_OPPOSITE_SWINGS"}
    rows = valid.to_dict("records")
    for second_index in range(len(rows) - 1, 0, -1):
        for first_index in range(second_index - 1, -1, -1):
            if rows[first_index]["pivot_type"] != rows[second_index]["pivot_type"]:
                result = fibonacci_retracements(rows[first_index], rows[second_index])
                result.update({"status": "COMPLETE", "anchor_method": "OBJECTIVE_LATEST_CONFIRMED_OPPOSITE_SWINGS"})
                return result
    return {"status": "INSUFFICIENT_CONFIRMED_SWINGS", "anchor_method": "OBJECTIVE_LATEST_CONFIRMED_OPPOSITE_SWINGS"}


def head_shoulders_candidates(bars: pd.DataFrame, swings: pd.DataFrame, *, shoulder_tolerance: float = 0.08) -> pd.DataFrame:
    """Conservative geometry-only H&S and inverse H&S candidates."""

    frame = normalize_bars(bars)
    records: list[dict[str, Any]] = []
    sequences = [
        ("HEAD_AND_SHOULDERS", ["SWING_HIGH", "SWING_LOW", "SWING_HIGH", "SWING_LOW", "SWING_HIGH"]),
        ("INVERSE_HEAD_AND_SHOULDERS", ["SWING_LOW", "SWING_HIGH", "SWING_LOW", "SWING_HIGH", "SWING_LOW"]),
    ]
    ordered = swings.sort_values("pivot_date").reset_index(drop=True)
    for pattern, types in sequences:
        for start in range(max(0, len(ordered) - 12), len(ordered) - 4):
            sample = ordered.iloc[start:start + 5]
            if sample["pivot_type"].tolist() != types:
                continue
            p = sample["price"].to_numpy(float)
            shoulders_close = abs(p[0] - p[4]) / max(abs((p[0] + p[4]) / 2), 1e-12) <= shoulder_tolerance
            head_valid = p[2] > max(p[0], p[4]) if pattern == "HEAD_AND_SHOULDERS" else p[2] < min(p[0], p[4])
            if not (shoulders_close and head_valid):
                continue
            neckline = float((p[1] + p[3]) / 2)
            after = frame.loc[frame["timestamp"].gt(sample.iloc[4]["confirmation_date"])]
            confirmed = after["Close"].lt(neckline) if pattern == "HEAD_AND_SHOULDERS" else after["Close"].gt(neckline)
            invalidated = after["Close"].gt(p[2]) if pattern == "HEAD_AND_SHOULDERS" else after["Close"].lt(p[2])
            if invalidated.any() and (not confirmed.any() or invalidated.idxmax() < confirmed.idxmax()):
                state = "INVALIDATED"
            elif confirmed.any():
                state = "CONFIRMED"
            else:
                state = "CANDIDATE"
            records.append({
                "pattern": pattern, "state": state,
                "left_shoulder_date": sample.iloc[0]["pivot_date"], "left_shoulder": p[0],
                "head_date": sample.iloc[2]["pivot_date"], "head": p[2],
                "right_shoulder_date": sample.iloc[4]["pivot_date"], "right_shoulder": p[4],
                "neckline": neckline, "known_from": sample.iloc[4]["confirmation_date"],
                "method": "CONSERVATIVE_CONFIRMED_SWING_GEOMETRY",
            })
    columns = ["pattern", "state", "left_shoulder_date", "left_shoulder", "head_date", "head", "right_shoulder_date", "right_shoulder", "neckline", "known_from", "method"]
    return pd.DataFrame(records, columns=columns)


def trendline_candidates(bars: pd.DataFrame, swings: pd.DataFrame, *, as_of: Any) -> pd.DataFrame:
    """Build reproducible lines from the latest two confirmed highs/lows."""

    frame = normalize_bars(bars)
    cutoff = pd.Timestamp(as_of)
    if cutoff.tzinfo is None:
        cutoff = cutoff.tz_localize("UTC")
    available = swings.loc[pd.to_datetime(swings["confirmation_date"], utc=True).le(cutoff)]
    records = []
    for pivot_type, line_type in (("SWING_LOW", "SUPPORT_TRENDLINE"), ("SWING_HIGH", "RESISTANCE_TRENDLINE")):
        anchors = available.loc[available["pivot_type"].eq(pivot_type)].tail(2)
        if len(anchors) != 2:
            continue
        first, second = anchors.iloc[0], anchors.iloc[1]
        positions = {timestamp: idx for idx, timestamp in enumerate(frame["timestamp"])}
        first_position = positions.get(first["pivot_date"])
        second_position = positions.get(second["pivot_date"])
        if first_position is None or second_position is None or second_position == first_position:
            continue
        slope = (second["price"] - first["price"]) / (second_position - first_position)
        after = frame.loc[frame["timestamp"].gt(second["confirmation_date"])].copy()
        after_positions = after.index.to_numpy() - second_position
        projected = second["price"] + slope * after_positions
        broken = after["Close"].lt(projected) if pivot_type == "SWING_LOW" else after["Close"].gt(projected)
        break_date = after.loc[broken, "timestamp"].iloc[0] if broken.any() else pd.NaT
        records.append({
            "line_type": line_type, "first_anchor_date": first["pivot_date"], "first_anchor_price": first["price"],
            "second_anchor_date": second["pivot_date"], "second_anchor_price": second["price"],
            "method": "TWO_LATEST_CONFIRMED_SAME_TYPE_SWINGS", "confirmation_date": second["confirmation_date"],
            "slope_per_bar": slope, "valid": pd.isna(break_date), "break_date": break_date,
        })
    return pd.DataFrame(records)


def calculate_technical_features(bars: pd.DataFrame, *, interval: str = "1D", config: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Run the common engine and return calculation layers for one asset/interval."""

    source = resample_bars(bars, interval) if interval != "1D" else normalize_bars(bars)
    annualization = 52 if interval == "1W" else 252
    indicators = classify_technical_states(calculate_indicators(source, annualization=annualization), config)
    candles = detect_candlesticks(source)
    settings = dict(config or {})
    swings = confirmed_swings(source, left_bars=int(settings.get("swing_left_bars", 3)), right_bars=int(settings.get("swing_right_bars", 3)))
    as_of = source["timestamp"].max()
    structures = support_resistance_candidates(swings, as_of=as_of)
    chart_patterns = head_shoulders_candidates(source, swings, shoulder_tolerance=float(settings.get("shoulder_tolerance", 0.08)))
    fib = objective_fibonacci(swings, as_of=as_of)
    trendlines = trendline_candidates(source, swings, as_of=as_of)
    return {"bars": source, "indicators": indicators, "candlesticks": candles, "swings": swings, "structures": structures, "chart_patterns": chart_patterns, "fibonacci": fib, "trendlines": trendlines}


@dataclass
class TechnicalEngine:
    """Incremental asset/interval interface; updates only the affected series."""

    config: Mapping[str, Any] = field(default_factory=dict)
    _bars: dict[tuple[str, str], pd.DataFrame] = field(default_factory=dict)
    _state: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)

    def seed(self, asset: str, interval: str, bars: pd.DataFrame) -> dict[str, Any]:
        key = (asset, interval)
        self._bars[key] = normalize_bars(bars, asset=asset)
        self._state[key] = calculate_technical_features(self._bars[key], interval="1D", config=self.config)
        return self._state[key]

    def new_bar(self, asset: str, interval: str, bar: Mapping[str, Any]) -> dict[str, Any]:
        if interval not in SUPPORTED_INTERVALS:
            raise ValueError(f"unsupported interval: {interval}")
        key = (asset, interval)
        update = pd.DataFrame([dict(bar)])
        existing = self._bars.get(key, pd.DataFrame())
        combined = pd.concat([existing, update], ignore_index=True) if not existing.empty else update
        self._bars[key] = normalize_bars(combined, asset=asset)
        self._state[key] = calculate_technical_features(self._bars[key], interval="1D", config=self.config)
        return self._state[key]

    def state(self, asset: str, interval: str) -> dict[str, Any] | None:
        return self._state.get((asset, interval))
