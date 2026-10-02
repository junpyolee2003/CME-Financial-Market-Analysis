"""NQ reference adapter for the reusable technical engine."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd
import yaml

from src.market.technical import calculate_technical_features, normalize_bars


ROOT = Path(__file__).resolve().parents[2]


TECHNICAL_CANDIDATES = (
    ("distance_to_MA20", "TREND", "Close / MA20 - 1"),
    ("distance_to_MA50", "TREND", "Close / MA50 - 1"),
    ("distance_to_MA100", "TREND", "Close / MA100 - 1"),
    ("distance_to_MA200", "TREND", "Close / MA200 - 1"),
    ("MA20_minus_MA50", "TREND", "MA20 / MA50 - 1"),
    ("MA50_minus_MA200", "TREND", "MA50 / MA200 - 1"),
    ("RSI14", "MOMENTUM", "Wilder-style 14-period RSI"),
    ("RSI14_change", "MOMENTUM", "One-bar change in RSI14"),
    ("MACD", "MOMENTUM", "EMA12 - EMA26"),
    ("MACD_histogram", "MOMENTUM", "MACD - 9-period MACD signal"),
    ("BB_percent_b", "VOLATILITY", "Position within 20-period 2-sigma bands"),
    ("BB_width", "VOLATILITY", "Bollinger band width / middle"),
    ("ATR_pct", "VOLATILITY", "ATR14 / Close"),
    ("realized_vol_20d", "VOLATILITY", "Annualized 20-period log-return volatility"),
    ("distance_to_20d_high", "PRICE_STRUCTURE", "Close / rolling 20-period high - 1"),
    ("distance_to_20d_low", "PRICE_STRUCTURE", "Close / rolling 20-period low - 1"),
    ("distance_to_52w_high", "PRICE_STRUCTURE", "Close / rolling 252-session high - 1"),
    ("breakout_state", "PRICE_STRUCTURE", "Close relative to prior 20-period range"),
    ("trend_state", "PRICE_STRUCTURE", "Config-governed descriptive trend state"),
    ("relative_volume", "VOLUME", "Volume / 20-period average volume"),
    ("nearest_support_distance", "PRICE_STRUCTURE", "Distance to nearest confirmed swing-low candidate"),
    ("nearest_resistance_distance", "PRICE_STRUCTURE", "Distance to nearest confirmed swing-high candidate"),
)


def load_nq_bars(config: Mapping[str, Any]) -> pd.DataFrame:
    spec = config["nq_price"]
    frame = pd.read_csv(ROOT / spec["path"], encoding="utf-8-sig")
    return normalize_bars(
        frame,
        asset=spec["asset"], symbol=spec["symbol"], contract=spec["contract"],
        provider=spec["provider"], source_role=spec["source_role"],
        adjustment_method=spec["adjustment_method"],
        continuous_or_actual_contract=spec["continuous_or_actual_contract"],
        freshness_status=spec["freshness_status"],
        invalid_ohlc_policy="EXCLUDE_WITH_AUDIT",
    )


def load_technical_settings(path: Path | None = None) -> dict[str, Any]:
    location = path or ROOT / "config/technical_engine_v1.yaml"
    return yaml.safe_load(location.read_text(encoding="utf-8"))


def technical_feature_catalog() -> pd.DataFrame:
    return pd.DataFrame([
        {
            "feature_id": feature, "category": category, "definition": definition,
            "timeframes": "DAILY|WEEKLY", "research_status": "CANDIDATE_UNVALIDATED",
            "predictive_claim": False, "common_engine": True,
        }
        for feature, category, definition in TECHNICAL_CANDIDATES
    ])


def _nearest_distances(close: float, structures: pd.DataFrame) -> tuple[float | None, float | None]:
    support = structures.loc[structures["structure_type"].eq("SUPPORT_CANDIDATE"), "price"]
    resistance = structures.loc[structures["structure_type"].eq("RESISTANCE_CANDIDATE"), "price"]
    support = support.loc[support.le(close)]
    resistance = resistance.loc[resistance.ge(close)]
    support_distance = close / support.max() - 1 if not support.empty else None
    resistance_distance = resistance.min() / close - 1 if not resistance.empty else None
    return support_distance, resistance_distance


def _value(value: Any) -> Any:
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    if pd.isna(value) if not isinstance(value, (dict, list, tuple)) else False:
        return None
    return value


def build_nq_technical_state(config: Mapping[str, Any]) -> dict[str, Any]:
    bars = load_nq_bars(config)
    technical_config = load_technical_settings(ROOT / config["technical_config"])
    state_settings = {
        "swing_left_bars": technical_config["swing"]["left_bars"],
        "swing_right_bars": technical_config["swing"]["right_bars"],
        "range_atr_multiple": technical_config["trend_state"]["range_atr_multiple"],
        "low_vol_ratio": technical_config["volatility_state"]["low_ratio_to_trailing_median"],
        "high_vol_ratio": technical_config["volatility_state"]["high_ratio_to_trailing_median"],
        "range_width_threshold": technical_config["range_width_threshold"],
        "shoulder_tolerance": technical_config["head_shoulders"]["shoulder_tolerance"],
    }
    daily = calculate_technical_features(bars, interval="1D", config=state_settings)
    weekly = calculate_technical_features(bars, interval="1W", config=state_settings)
    snapshots = []
    for timeframe, state in (("DAILY", daily), ("WEEKLY", weekly)):
        latest = state["indicators"].iloc[-1]
        close = float(latest["Close"])
        support_distance, resistance_distance = _nearest_distances(close, state["structures"])
        candle = state["candlesticks"].iloc[-1]
        patterns = [column.upper() for column in ("doji", "hammer", "inverted_hammer", "shooting_star", "bullish_engulfing", "bearish_engulfing") if bool(candle[column])]
        row = {
            "as_of": latest["timestamp"], "asset": "NQ", "symbol": "NQ=F", "timeframe": timeframe,
            "price_source": latest["provider"], "price_source_role": latest["source_role"],
            "continuous_or_actual_contract": latest["continuous_or_actual_contract"],
            "Close": close, "trend_state": latest["trend_state"], "volatility_state": latest["volatility_state"],
            "MA5": latest["MA5"], "MA20": latest["MA20"], "MA50": latest["MA50"], "MA100": latest["MA100"], "MA200": latest["MA200"],
            "RSI14": latest["RSI14"], "MACD": latest["MACD"], "MACD_signal": latest["MACD_signal"], "MACD_histogram": latest["MACD_histogram"],
            "ATR14": latest["ATR14"], "ATR_pct": latest["ATR_pct"],
            "BB_middle": latest["BB_middle"], "BB_upper": latest["BB_upper"], "BB_lower": latest["BB_lower"], "BB_width": latest["BB_width"], "BB_percent_b": latest["BB_percent_b"],
            "realized_vol_20d": latest["realized_vol_20d"], "relative_volume": latest["relative_volume"],
            "nearest_support_distance": support_distance, "nearest_resistance_distance": resistance_distance,
            "breakout_state": latest["breakout_state"], "range_state": latest["range_state"],
            "candlestick_patterns": "|".join(patterns) if patterns else "NONE",
            "head_shoulders_candidate_status": "NOT_DETECTED" if state["chart_patterns"].empty else "|".join(state["chart_patterns"]["state"].astype(str).unique()),
            "fibonacci_status": state["fibonacci"].get("status"),
            "fibonacci_anchor_metadata": json.dumps(state["fibonacci"], default=str, sort_keys=True),
            "predictive_claim": False, "valid_for_actual_contract_execution_levels": False,
        }
        snapshots.append({key: _value(value) for key, value in row.items()})
    snapshot = pd.DataFrame(snapshots)

    structure_rows = []
    candle_rows = []
    chart_rows = []
    for timeframe, state in (("DAILY", daily), ("WEEKLY", weekly)):
        latest_close = float(state["indicators"].iloc[-1]["Close"])
        for item in state["structures"].to_dict("records"):
            structure_rows.append({"timeframe": timeframe, **item, "current_close": latest_close, "distance_from_close": float(item["price"]) / latest_close - 1, "usable_only_after_confirmation": True})
        latest_candle = state["candlesticks"].iloc[-1]
        for pattern in ("doji", "hammer", "inverted_hammer", "shooting_star", "bullish_engulfing", "bearish_engulfing"):
            candle_rows.append({"as_of": latest_candle["timestamp"], "timeframe": timeframe, "pattern": pattern.upper(), "detected": bool(latest_candle[pattern]), "definition_type": "DETERMINISTIC_RULE", "predictive_claim": False})
        for item in state["chart_patterns"].to_dict("records"):
            chart_rows.append({"timeframe": timeframe, "structure": item["pattern"], "status": item["state"], "details": json.dumps(item, default=str, sort_keys=True), "predictive_claim": False})
        if state["chart_patterns"].empty:
            for pattern in ("HEAD_AND_SHOULDERS", "INVERSE_HEAD_AND_SHOULDERS"):
                chart_rows.append({"timeframe": timeframe, "structure": pattern, "status": "NOT_DETECTED", "details": "{}", "predictive_claim": False})
        chart_rows.append({"timeframe": timeframe, "structure": "FIBONACCI", "status": state["fibonacci"].get("status"), "details": json.dumps(state["fibonacci"], default=str, sort_keys=True), "predictive_claim": False})
        if state["trendlines"].empty:
            chart_rows.append({"timeframe": timeframe, "structure": "TRENDLINE", "status": "INSUFFICIENT_CONFIRMED_ANCHORS", "details": "{}", "predictive_claim": False})
        else:
            for item in state["trendlines"].to_dict("records"):
                chart_rows.append({"timeframe": timeframe, "structure": item["line_type"], "status": "VALID" if item["valid"] else "BROKEN", "details": json.dumps(item, default=str, sort_keys=True), "predictive_claim": False})
    structures = pd.DataFrame(structure_rows)
    candles = pd.DataFrame(candle_rows)
    charts = pd.DataFrame(chart_rows)
    return {
        "daily": daily, "weekly": weekly, "snapshot": snapshot,
        "structures": structures, "candles": candles, "charts": charts,
        "input_quality_audit": dict(bars.attrs),
    }
