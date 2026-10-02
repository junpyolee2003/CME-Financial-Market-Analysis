"""Yahoo auxiliary polling adapter; never claims exchange-entitled realtime data."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

import pandas as pd
import yfinance as yf

from src.nq.live import normalize_quote
from src.nq.providers.base import MarketDataProvider, ProviderError


class YahooAuxiliaryProvider(MarketDataProvider):
    def __init__(self, *, poll_seconds: int = 60, downloader: Any = yf.download) -> None:
        if poll_seconds < 60:
            raise ValueError("Yahoo auxiliary polling interval must be at least 60 seconds")
        self.poll_seconds = poll_seconds
        self.downloader = downloader
        self.symbols: set[str] = set()
        self.latest: dict[str, dict[str, Any]] = {}
        self.connected = False

    def connect(self) -> None:
        self.connected = True

    def disconnect(self) -> None:
        self.connected = False

    def subscribe(self, symbols: Iterable[str]) -> None:
        self.symbols.update(str(symbol) for symbol in symbols)

    def unsubscribe(self, symbols: Iterable[str]) -> None:
        self.symbols.difference_update(str(symbol) for symbol in symbols)

    def poll(self, symbol: str, *, received_at: Any | None = None) -> Mapping[str, Any]:
        frame = self.downloader(
            symbol,
            period="2d",
            interval="1d",
            progress=False,
            auto_adjust=False,
            threads=False,
            timeout=20,
        )
        if frame is None or frame.empty:
            raise ProviderError("Yahoo returned no quote rows")
        if isinstance(frame.columns, pd.MultiIndex):
            frame.columns = frame.columns.get_level_values(0)
        closes = pd.to_numeric(frame["Close"], errors="coerce").dropna()
        if closes.empty:
            raise ProviderError("Yahoo quote response has no valid Close")
        price = float(closes.iloc[-1])
        previous = float(closes.iloc[-2]) if len(closes) > 1 else None
        timestamp = pd.Timestamp(closes.index[-1])
        if timestamp.tzinfo is None:
            timestamp = timestamp.tz_localize("UTC")
        received = received_at or datetime.now(timezone.utc)
        received_timestamp = pd.Timestamp(received)
        received_timestamp = received_timestamp.tz_localize("UTC") if received_timestamp.tzinfo is None else received_timestamp.tz_convert("UTC")
        quote = normalize_quote(
            symbol=symbol,
            asset_type="FUTURES_CONTINUOUS_AUXILIARY" if symbol.endswith("=F") or symbol == "DX-Y.NYB" else "US_EQUITY_ETF",
            price=price,
            previous_close=previous,
            source="Yahoo Finance",
            source_role="AUXILIARY",
            source_timestamp=timestamp,
            received_at=received,
            realtime_claim="AUXILIARY",
            stale_after_seconds=180,
        )
        same_observation_date = timestamp.date() == received_timestamp.date()
        quote.update({
            "data_mode": "EOD_AUXILIARY",
            "bar_interval": "1D",
            "is_realtime": False,
            "freshness_status": "FRESH_EOD" if same_observation_date else "STALE",
            "freshness_basis": "TRADING_DATE" if same_observation_date else "TRADING_DATE_LAG",
        })
        self.latest[symbol] = quote
        return quote

    def get_quote(self, symbol: str) -> Mapping[str, Any] | None:
        return self.latest.get(symbol)

    def health(self) -> Mapping[str, Any]:
        return {"provider": "Yahoo Finance", "status": "AUXILIARY", "symbols": sorted(self.latest)}
