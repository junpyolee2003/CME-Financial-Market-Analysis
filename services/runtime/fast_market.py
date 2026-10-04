"""Fast operational market overlay over free Binance TradFi proxy bars.

This layer is deliberately separate from the frozen Parts 6B/6C/7 research and
from the slower macro-regime engine. It provides near-realtime descriptive
momentum/volatility context only. The upstream instruments are proxies, not CME
contracts, and are never valid for execution/P&L/reference-price use.
"""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite

import pandas as pd

from src.market.technical import calculate_indicators, normalize_bars
from .market_data import BINANCE_PROXY_SYMBOLS, _aggregate_bars, fetch_binance_proxy_bars


FAST_MARKET_ASSETS = ("NQ", "GC", "SI", "CL", "NG")


def _safe(value):
    if value is None or pd.isna(value):
        return None
    result = float(value)
    return result if isfinite(result) else None


def _sign(value: float | None, threshold: float = 0.0) -> int | None:
    if value is None:
        return None
    if value > threshold:
        return 1
    if value < -threshold:
        return -1
    return 0


def _bars_frame(asset: str, rows: list[dict]) -> pd.DataFrame:
    frame = pd.DataFrame(rows).rename(
        columns={
            "event_time": "timestamp",
            "open": "Open",
            "high": "High",
            "low": "Low",
            "close": "Close",
            "volume": "Volume",
        }
    )
    return normalize_bars(
        frame,
        asset=asset,
        symbol=BINANCE_PROXY_SYMBOLS.get(asset),
        contract="BINANCE_TRADFI_PROXY",
        provider="Binance Futures TradFi",
        source_role="REALTIME_TRADFI_PROXY_NOT_CME",
        continuous_or_actual_contract="PROXY_PERPETUAL_NOT_CME",
        freshness_status="LIVE_PROXY",
        invalid_ohlc_policy="EXCLUDE_WITH_AUDIT",
    )


def _snapshot(asset: str, rows: list[dict], interval: str) -> dict:
    frame = _bars_frame(asset, rows)
    if frame.empty:
        return {"interval": interval, "status": "NO_DATA"}

    annualization = {
        "1m": 252 * 390,
        "5m": 252 * 78,
        "15m": 252 * 26,
    }.get(interval, 252)
    calculated = calculate_indicators(frame, annualization=annualization)
    latest = calculated.iloc[-1]
    prior = calculated.iloc[:-1]
    prior20 = prior.tail(20)
    close = float(latest["Close"])

    breakout = "NO_BREAK"
    if len(prior20) >= 20:
        if close > float(prior20["High"].max()):
            breakout = "BREAKOUT_20BAR"
        elif close < float(prior20["Low"].min()):
            breakout = "BREAKDOWN_20BAR"

    atr_series = pd.to_numeric(calculated["ATR_pct"], errors="coerce").dropna()
    atr_current = _safe(latest.get("ATR_pct"))
    atr_baseline = _safe(atr_series.tail(60).median()) if not atr_series.empty else None
    atr_ratio = (
        atr_current / atr_baseline
        if atr_current is not None and atr_baseline not in (None, 0)
        else None
    )

    return {
        "interval": interval,
        "status": "READY",
        "bar_count": int(len(calculated)),
        "source_timestamp": latest["timestamp"].isoformat(),
        "close": close,
        "rsi14": _safe(latest.get("RSI14")),
        "macd": _safe(latest.get("MACD")),
        "macd_signal": _safe(latest.get("MACD_signal")),
        "macd_histogram": _safe(latest.get("MACD_histogram")),
        "atr14": _safe(latest.get("ATR14")),
        "atr_pct": atr_current,
        "atr_vs_recent_median": atr_ratio,
        "relative_volume": _safe(latest.get("relative_volume")),
        "breakout_state": breakout,
    }


def _return(close: pd.Series, bars_back: int) -> float | None:
    if len(close) <= bars_back:
        return None
    current = float(close.iloc[-1])
    prior = float(close.iloc[-1 - bars_back])
    return current / prior - 1.0 if prior else None


def compute_fast_market_overlay(
    asset: str,
    minute_bars: list[dict],
    *,
    retrieved_at: str | None = None,
    upstream_source_timestamp: str | None = None,
) -> dict:
    """Compute a deterministic intraday overlay from one-minute proxy bars."""
    asset = asset.upper()
    if asset not in FAST_MARKET_ASSETS:
        raise ValueError(f"UNSUPPORTED_FAST_MARKET_ASSET:{asset}")
    if not minute_bars:
        raise ValueError("FAST_MARKET_MINUTE_BARS_REQUIRED")

    one = minute_bars
    five = _aggregate_bars(one, 300)
    fifteen = _aggregate_bars(one, 900)
    one_frame = _bars_frame(asset, one)
    close = one_frame["Close"]

    returns = {
        "return_1m": _return(close, 1),
        "return_5m": _return(close, 5),
        "return_15m": _return(close, 15),
        "return_60m": _return(close, 60),
    }
    snapshots = {
        "1m": _snapshot(asset, one, "1m"),
        "5m": _snapshot(asset, five, "5m"),
        "15m": _snapshot(asset, fifteen, "15m"),
    }

    five_snap = snapshots["5m"]
    votes: list[int] = []
    for value in (returns["return_5m"], returns["return_15m"], returns["return_60m"]):
        vote = _sign(value)
        if vote is not None:
            votes.append(vote)

    hist = five_snap.get("macd_histogram")
    if hist is not None:
        votes.append(1 if hist > 0 else -1 if hist < 0 else 0)

    rsi = five_snap.get("rsi14")
    if rsi is not None:
        votes.append(1 if rsi >= 55 else -1 if rsi <= 45 else 0)

    breakout = five_snap.get("breakout_state")
    if breakout == "BREAKOUT_20BAR":
        votes.append(1)
    elif breakout == "BREAKDOWN_20BAR":
        votes.append(-1)

    score = sum(votes) / len(votes) if votes else None
    directional_state = (
        "BULLISH_INTRADAY"
        if score is not None and score >= 0.34
        else "BEARISH_INTRADAY"
        if score is not None and score <= -0.34
        else "MIXED_INTRADAY"
    )

    atr_ratio = five_snap.get("atr_vs_recent_median")
    volatility_state = (
        "VOLATILITY_EXPANSION"
        if atr_ratio is not None and atr_ratio >= 1.35
        else "VOLATILITY_COMPRESSION"
        if atr_ratio is not None and atr_ratio <= 0.75
        else "VOLATILITY_NORMAL"
    )

    relative_volume = five_snap.get("relative_volume")
    volume_state = (
        "HIGH_PROXY_VOLUME"
        if relative_volume is not None and relative_volume >= 1.5
        else "LOW_PROXY_VOLUME"
        if relative_volume is not None and relative_volume <= 0.5
        else "NORMAL_PROXY_VOLUME"
    )

    now = datetime.now(timezone.utc)
    retrieved = retrieved_at or now.isoformat()
    latest_timestamp = (
        upstream_source_timestamp
        or snapshots["1m"].get("source_timestamp")
        or minute_bars[-1].get("event_time")
    )
    return {
        "schema_version": "1.0",
        "dataset_id": f"{asset}_FAST_MARKET_OVERLAY",
        "asset": asset,
        "provider": "Binance Futures TradFi",
        "symbol": BINANCE_PROXY_SYMBOLS[asset],
        "source_role": "REALTIME_TRADFI_PROXY_NOT_CME",
        "historical_or_current": "CURRENT_OPERATIONAL_STATE",
        "actual_contract": False,
        "proxy": True,
        "upstream_realtime_proxy": True,
        "realtime_claim": False,
        "cme_realtime_claim": False,
        "analysis_cadence_seconds": 60,
        "price_role": "BINANCE_TRADFI_PROXY_ANALYSIS_NOT_CME",
        "volume_role": "PROXY_CONTRACT_VOLUME_NOT_CME_VOLUME",
        "source_timestamp": latest_timestamp,
        "retrieved_at": retrieved,
        "last_successful_update": now.isoformat(),
        "freshness_status": "CURRENT_SCHEDULED_PROXY",
        "latest_price": snapshots["1m"].get("close"),
        "returns": returns,
        "intervals": snapshots,
        "directional_score": score,
        "directional_state": directional_state,
        "volatility_state": volatility_state,
        "volume_state": volume_state,
        "trade_signal": None,
        "valid_for_actual_contract_execution": False,
        "frozen_model_refit_performed": False,
        "limitations": [
            "Binance TradFi perpetual proxy 기반 운영 오버레이이며 CME 선물 계약가격이 아닙니다.",
            "가격·거래량은 주문, 손절, 목표가, 계약수, CME P&L 계산에 사용하지 않습니다.",
            "Part 6C 예측이나 Part 7 검증 전략을 재학습·재적합·덮어쓰지 않습니다.",
        ],
    }


def refresh_fast_market_overlay(asset: str) -> dict:
    """Fetch one public 1m proxy series and compute all fast-layer intervals locally."""
    asset = asset.upper()
    payload = fetch_binance_proxy_bars(asset, "1m", 1500)
    if payload.get("status") != "OK" or not payload.get("bars"):
        raise RuntimeError(f"FAST_MARKET_PROVIDER_UNAVAILABLE:{asset}")
    return compute_fast_market_overlay(
        asset,
        list(payload["bars"]),
        retrieved_at=payload.get("retrieved_at"),
        upstream_source_timestamp=payload.get("source_timestamp"),
    )
