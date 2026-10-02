"""Optional Finnhub streaming adapter with explicit entitlement classification."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import time
from typing import Any, Callable, Iterable, Mapping

import pandas as pd

from src.nq.live import normalize_quote
from src.nq.providers.base import MarketDataProvider, ProviderError


def _websocket_connector(url: str) -> Any:
    try:
        import websocket
    except ImportError as exc:
        raise ProviderError("websocket-client is required for Finnhub streaming") from exc
    return websocket.create_connection(url, timeout=5)


def classify_finnhub_entitlement(
    *,
    source_timestamp: Any | None,
    received_at: Any | None = None,
    authentication_error: bool = False,
    entitlement_error: bool = False,
) -> str:
    if authentication_error or entitlement_error:
        return "ENTITLEMENT_BLOCKED"
    if source_timestamp is None:
        return "UNKNOWN"
    source = pd.Timestamp(source_timestamp, unit="ms", tz="UTC") if isinstance(source_timestamp, (int, float)) else pd.Timestamp(source_timestamp)
    if source.tzinfo is None:
        source = source.tz_localize("UTC")
    received = pd.Timestamp(received_at or datetime.now(timezone.utc))
    if received.tzinfo is None:
        received = received.tz_localize("UTC")
    age = max(0.0, float((received - source).total_seconds()))
    if age <= 30:
        return "REALTIME_ENTITLED"
    if age <= 20 * 60:
        return "DELAYED"
    return "EOD"


class FinnhubLiveProvider(MarketDataProvider):
    def __init__(
        self,
        api_key: str,
        *,
        connector: Callable[[str], Any] | None = None,
        websocket_url: str = "wss://ws.finnhub.io",
        backoff: Iterable[int] = (1, 2, 4, 8, 16),
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.api_key = api_key.strip()
        self.connector = connector or _websocket_connector
        self.websocket_url = websocket_url
        self.backoff = tuple(backoff)
        self.sleeper = sleeper
        self.connection: Any | None = None
        self.latest: dict[str, dict[str, Any]] = {}
        self.status = "UNKNOWN" if self.api_key else "KEY_MISSING"

    def connect(self) -> None:
        if not self.api_key:
            raise ProviderError("FINNHUB_API_KEY is required")
        self.connection = self.connector(f"{self.websocket_url}?token={self.api_key}")

    def disconnect(self) -> None:
        if self.connection is not None and hasattr(self.connection, "close"):
            self.connection.close()
        self.connection = None

    def subscribe(self, symbols: Iterable[str]) -> None:
        if self.connection is None:
            raise ProviderError("Finnhub provider is not connected")
        for symbol in symbols:
            self.connection.send(json.dumps({"type": "subscribe", "symbol": symbol}))

    def unsubscribe(self, symbols: Iterable[str]) -> None:
        if self.connection is None:
            return
        for symbol in symbols:
            self.connection.send(json.dumps({"type": "unsubscribe", "symbol": symbol}))

    def heartbeat(self) -> None:
        if self.connection is None:
            raise ProviderError("Finnhub provider is not connected")
        self.connection.send(json.dumps({"type": "ping"}))

    def ingest_message(self, payload: Mapping[str, Any], received_at: Any | None = None) -> None:
        if payload.get("type") == "error":
            message = str(payload.get("msg", "")).lower()
            blocked = "auth" in message or "premium" in message or "access" in message
            self.status = "ENTITLEMENT_BLOCKED" if blocked else "UNKNOWN"
            return
        trades = payload.get("data", [])
        if not isinstance(trades, list):
            return
        for trade in trades:
            if not isinstance(trade, Mapping) or not trade.get("s"):
                continue
            claim = classify_finnhub_entitlement(source_timestamp=trade.get("t"), received_at=received_at)
            self.status = claim
            source_time = pd.Timestamp(trade["t"], unit="ms", tz="UTC")
            self.latest[str(trade["s"])] = normalize_quote(
                symbol=str(trade["s"]), asset_type="US_EQUITY", price=float(trade["p"]),
                previous_close=None, source="Finnhub", source_role="LIVE_CANDIDATE",
                source_timestamp=source_time, received_at=received_at,
                realtime_claim=claim if claim != "ENTITLEMENT_BLOCKED" else "UNKNOWN",
                stale_after_seconds=30,
            )

    def run_with_reconnect(self, action: Callable[[], None]) -> int:
        attempts = 0
        for delay in (0, *self.backoff):
            if delay:
                self.sleeper(delay)
            attempts += 1
            try:
                self.connect()
                action()
                return attempts
            except Exception:
                self.disconnect()
        raise ProviderError(f"Finnhub reconnect exhausted after {attempts} attempts")

    def run_smoke_test(
        self,
        symbols: Iterable[str],
        *,
        duration_seconds: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> Mapping[str, Any]:
        governed = sorted({str(symbol).upper().strip() for symbol in symbols if str(symbol).strip()})
        if not governed:
            raise ValueError("at least one Finnhub symbol is required")
        if duration_seconds <= 0:
            raise ValueError("duration_seconds must be positive")
        deadline = clock() + duration_seconds

        def receive() -> None:
            self.subscribe(governed)
            try:
                while clock() < deadline:
                    try:
                        raw = self.connection.recv()
                    except Exception as exc:
                        if "timeout" in type(exc).__name__.lower():
                            continue
                        raise
                    if not raw:
                        continue
                    try:
                        payload = json.loads(raw) if isinstance(raw, str) else raw
                    except json.JSONDecodeError:
                        continue
                    if isinstance(payload, Mapping):
                        self.ingest_message(payload)
            finally:
                self.unsubscribe(governed)

        try:
            attempts = self.run_with_reconnect(receive)
        finally:
            self.disconnect()
        return {
            "provider": "Finnhub",
            "classification": self.status,
            "symbols": governed,
            "quotes": [self.latest[symbol] for symbol in governed if symbol in self.latest],
            "reconnect_attempts": attempts,
        }

    def get_quote(self, symbol: str) -> Mapping[str, Any] | None:
        return self.latest.get(symbol)

    def health(self) -> Mapping[str, Any]:
        return {"provider": "Finnhub", "status": self.status, "symbols": sorted(self.latest)}
