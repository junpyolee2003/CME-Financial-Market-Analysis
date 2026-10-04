"""Read-only market-data adapters for the trading-workstation chart.

Massive supplies dated CME-family futures history. Binance TradFi contracts are
realtime proxies only: they are never relabeled as CME futures, never used as
CME volume, and never used for execution/P&L. Missing providers stay explicit;
no synthetic bars or gap filling are permitted.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from math import isfinite
from typing import AsyncIterator

import httpx
import websockets


MASSIVE_PRODUCTS = {
    "NQ": "NQ", "GC": "GC", "SI": "SI", "HG": "HG", "CL": "CL", "NG": "NG",
    "ES": "ES", "ZT": "ZT", "ZF": "ZF", "ZN": "ZN", "ZB": "ZB", "UB": "UB",
}
BINANCE_PROXY_SYMBOLS = {
    "NQ": "QQQUSDT",
    "GC": "XAUUSDT",
    "SI": "XAGUSDT",
    "HG": "COPPERUSDT",
    "CL": "CLUSDT",
    "NG": "NATGASUSDT",
    "ES": "SPYUSDT",
}
INTERVAL_SECONDS = {
    "1m": 60, "5m": 300, "10m": 600, "15m": 900,
    "1h": 3600, "4h": 14400, "1D": 86400, "1W": 604800,
}
MASSIVE_RESOLUTIONS = {
    "1m": "1min", "5m": "5min", "10m": "10min", "15m": "15min",
    "1h": "1hour", "4h": "4hour", "1D": "1session", "1W": "1week",
}
BINANCE_INTERVALS = {
    "1m": "1m", "5m": "5m", "10m": "5m", "15m": "15m",
    "1h": "1h", "4h": "4h", "1D": "1d", "1W": "1w",
}

MASSIVE_BASE = os.getenv("MASSIVE_FUTURES_BASE_URL", "https://api.massive.com").rstrip("/")
BINANCE_REST_BASE = os.getenv("BINANCE_FUTURES_REST_BASE", "https://fapi.binance.com").rstrip("/")
BINANCE_WS_BASE = os.getenv("BINANCE_FUTURES_WS_BASE", "wss://fstream.binance.com/market").rstrip("/")

_PROXY_HISTORY_CACHE: dict[tuple[str, str], dict] = {}


class MarketDataError(RuntimeError):
    pass


def _asset(asset: str) -> str:
    value = asset.upper()
    if value not in MASSIVE_PRODUCTS:
        raise MarketDataError(f"UNSUPPORTED_ASSET:{value}")
    return value


def _seconds(interval: str) -> int:
    try:
        return INTERVAL_SECONDS[interval]
    except KeyError as exc:
        raise MarketDataError(f"UNSUPPORTED_INTERVAL:{interval}") from exc


def _iso_from_ns(value: int | float) -> str:
    return datetime.fromtimestamp(float(value) / 1_000_000_000, timezone.utc).isoformat()


def _iso_from_ms(value: int | float) -> str:
    return datetime.fromtimestamp(float(value) / 1000, timezone.utc).isoformat()


def market_data_sources(asset: str) -> dict:
    asset = _asset(asset)
    delay = max(0, int(os.getenv("MASSIVE_FUTURES_DELAY_SECONDS", "28800")))
    proxy = BINANCE_PROXY_SYMBOLS.get(asset)
    return {
        "asset": asset,
        "sources": [
            {
                "id": "massive", "provider": "Massive Futures",
                "configured": bool(os.getenv("MASSIVE_API_KEY")),
                "actual_contract": True, "proxy": False, "realtime_claim": False,
                "cme_realtime_claim": False, "declared_delay_seconds": delay,
                "source_role": "ACTUAL_CME_CONTRACT_DELAYED_HISTORY",
                "label_ko": "실제 CME 계열 계약 · 지연", "requires_api_key": True,
            },
            {
                "id": "binance_proxy", "provider": "Binance Futures TradFi",
                "configured": proxy is not None, "symbol": proxy,
                "actual_contract": False, "proxy": True,
                "realtime_claim": proxy is not None, "cme_realtime_claim": False,
                "declared_delay_seconds": 0,
                "source_role": "REALTIME_TRADFI_PROXY_NOT_CME",
                "label_ko": "실시간 시장 Proxy · CME 계약가격 아님",
                "requires_api_key": False,
            },
            {
                "id": "yahoo_aux", "provider": "Yahoo Finance",
                "configured": asset in {"NQ", "GC", "SI", "CL", "NG", "ES", "HG"},
                "actual_contract": False, "proxy": False, "realtime_claim": False,
                "cme_realtime_claim": False,
                "source_role": "AUXILIARY_CONTINUOUS_MARKET_CONTEXT",
                "label_ko": "기존 보조 연속선물 · 실시간 아님",
                "requires_api_key": False,
            },
        ],
    }


def _http_json(url: str, params: dict) -> object:
    try:
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            response = client.get(url, params=params)
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise MarketDataError(f"PROVIDER_REQUEST_FAILED:{type(exc).__name__}") from exc


def _massive_contract(asset: str) -> tuple[str, str]:
    override = os.getenv(f"MASSIVE_{asset}_CONTRACT")
    if override:
        return override.strip().upper(), "ENV_OVERRIDE"
    api_key = os.getenv("MASSIVE_API_KEY")
    if not api_key:
        raise MarketDataError("MASSIVE_API_KEY_REQUIRED")
    today = datetime.now(timezone.utc).date().isoformat()
    payload = _http_json(
        f"{MASSIVE_BASE}/futures/v1/contracts",
        {
            "product_code": MASSIVE_PRODUCTS[asset],
            "active": "true",
            "date": today,
            "type": "single",
            "limit": 100,
            "sort": "days_to_maturity.asc",
            "apiKey": api_key,
        },
    )
    rows = list((payload or {}).get("results") or []) if isinstance(payload, dict) else []
    active = [row for row in rows if row.get("active") is True and row.get("ticker")]
    if not active:
        raise MarketDataError(f"MASSIVE_ACTIVE_CONTRACT_NOT_FOUND:{asset}")
    min_days = max(0, int(os.getenv("MASSIVE_MIN_DAYS_TO_MATURITY", "3")))
    preferred = [
        row for row in active
        if row.get("days_to_maturity") is not None
        and int(row["days_to_maturity"]) >= min_days
    ] or active
    preferred.sort(
        key=lambda row: (
            int(row.get("days_to_maturity") if row.get("days_to_maturity") is not None else 999999),
            str(row.get("last_trade_date") or "9999-12-31"),
        )
    )
    return str(preferred[0]["ticker"]).upper(), "NEAREST_ACTIVE_AFTER_MIN_DAYS"


def fetch_massive_bars(asset: str, interval: str, limit: int = 1000) -> dict:
    asset = _asset(asset)
    _seconds(interval)
    api_key = os.getenv("MASSIVE_API_KEY")
    if not api_key:
        raise MarketDataError("MASSIVE_API_KEY_REQUIRED")
    contract, selection = _massive_contract(asset)
    payload = _http_json(
        f"{MASSIVE_BASE}/futures/v1/aggs/{contract}",
        {
            "resolution": MASSIVE_RESOLUTIONS[interval],
            "limit": max(1, min(int(limit), 5000)),
            "sort": "window_start.desc",
            "apiKey": api_key,
        },
    )
    rows = list((payload or {}).get("results") or []) if isinstance(payload, dict) else []
    bars = []
    for row in reversed(rows):
        try:
            bar = {
                "event_time": _iso_from_ns(row["window_start"]),
                "open": float(row["open"]), "high": float(row["high"]),
                "low": float(row["low"]), "close": float(row["close"]),
                "volume": float(row["volume"]) if row.get("volume") is not None else None,
            }
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if all(isfinite(bar[key]) for key in ("open", "high", "low", "close")):
            bars.append(bar)
    delay = max(0, int(os.getenv("MASSIVE_FUTURES_DELAY_SECONDS", "28800")))
    now = datetime.now(timezone.utc)
    return {
        "status": "OK" if bars else "NO_DATA", "asset": asset, "interval": interval,
        "provider": "Massive Futures", "contract": contract,
        "contract_selection": selection,
        "source_role": "ACTUAL_CME_CONTRACT_DELAYED_HISTORY",
        "actual_contract": True, "proxy": False, "realtime_claim": False,
        "cme_realtime_claim": False, "declared_delay_seconds": delay,
        "freshness_status": "DELAYED",
        "source_timestamp": bars[-1]["event_time"] if bars else None,
        "retrieved_at": now.isoformat(),
        "bar_completion_status": "HISTORICAL_DELAYED_BARS",
        "volume_role": "ACTUAL_CONTRACT_TRADE_VOLUME", "bars": bars,
        "limitations": [
            "Massive Futures 지연 계약 데이터이며 실시간 CME 체결가격으로 표시하지 않습니다.",
            "자동 계약 선택은 만기까지 최소 일수 이후 가장 가까운 활성 단일계약 기준이며 MASSIVE_<ASSET>_CONTRACT로 고정할 수 있습니다.",
        ],
    }


def _aggregate_bars(bars: list[dict], seconds: int) -> list[dict]:
    out: list[dict] = []
    current: dict | None = None
    bucket_value: int | None = None
    for bar in bars:
        stamp = datetime.fromisoformat(str(bar["event_time"]).replace("Z", "+00:00"))
        bucket = int(stamp.timestamp()) // seconds * seconds
        if current is None or bucket != bucket_value:
            current = {
                "event_time": datetime.fromtimestamp(bucket, timezone.utc).isoformat(),
                "open": float(bar["open"]), "high": float(bar["high"]),
                "low": float(bar["low"]), "close": float(bar["close"]),
                "volume": float(bar["volume"]) if bar.get("volume") is not None else None,
            }
            out.append(current)
            bucket_value = bucket
        else:
            current["high"] = max(float(current["high"]), float(bar["high"]))
            current["low"] = min(float(current["low"]), float(bar["low"]))
            current["close"] = float(bar["close"])
            current["volume"] = (
                float(current["volume"]) + float(bar["volume"])
                if current["volume"] is not None and bar.get("volume") is not None
                else None
            )
    return out


def _parse_binance_klines(payload: object) -> list[dict]:
    if not isinstance(payload, list):
        raise MarketDataError("BINANCE_PROXY_INVALID_RESPONSE")
    bars = []
    for row in payload:
        try:
            bar = {
                "event_time": _iso_from_ms(row[0]),
                "open": float(row[1]),
                "high": float(row[2]),
                "low": float(row[3]),
                "close": float(row[4]),
                "volume": float(row[5]),
            }
        except (IndexError, TypeError, ValueError, OverflowError):
            continue
        if all(isfinite(bar[key]) for key in ("open", "high", "low", "close")):
            bars.append(bar)
    return bars


def _binance_proxy_payload(asset: str, interval: str, bars: list[dict], *, history_mode: str, history_complete: bool, page_count: int) -> dict:
    symbol = BINANCE_PROXY_SYMBOLS[asset]
    now = datetime.now(timezone.utc)
    return {
        "status": "OK" if bars else "NO_DATA",
        "asset": asset,
        "interval": interval,
        "provider": "Binance Futures TradFi",
        "symbol": symbol,
        "source_role": "REALTIME_TRADFI_PROXY_NOT_CME",
        "actual_contract": False,
        "proxy": True,
        "realtime_claim": True,
        "cme_realtime_claim": False,
        "declared_delay_seconds": 0,
        "freshness_status": "LIVE_PROXY",
        "source_timestamp": bars[-1]["event_time"] if bars else None,
        "earliest_event_time": bars[0]["event_time"] if bars else None,
        "retrieved_at": now.isoformat(),
        "bar_completion_status": "LATEST_PROXY_BAR_MAY_BE_OPEN",
        "volume_role": "PROXY_CONTRACT_VOLUME_NOT_CME_VOLUME",
        "history_mode": history_mode,
        "history_complete": history_complete,
        "history_page_count": page_count,
        "bar_count": len(bars),
        "bars": bars,
        "limitations": [
            f"{symbol}은(는) Binance TradFi perpetual 실시간 proxy이며 {asset} CME 선물 계약가격이 아닙니다.",
            "Proxy 거래량은 CME 거래량이 아니며 CME 손익·진입가·손절가·계약수 산정에 사용하지 않습니다.",
            "Proxy 과거 이력은 해당 Binance 상품 상장 시점까지만 존재하며 Yahoo 장기 연속선물 가격축과 합성하지 않습니다.",
        ],
    }


def fetch_binance_proxy_bars(asset: str, interval: str, limit: int = 1000) -> dict:
    """Fetch the most recent proxy bars for lightweight/runtime calculations."""
    asset = _asset(asset)
    seconds = _seconds(interval)
    symbol = BINANCE_PROXY_SYMBOLS.get(asset)
    if not symbol:
        raise MarketDataError(f"BINANCE_PROXY_NOT_CONFIGURED:{asset}")
    base_interval = BINANCE_INTERVALS[interval]
    requested = max(1, min(int(limit), 1500))
    upstream_limit = min(1500, requested * 2) if interval == "10m" else requested
    payload = _http_json(
        f"{BINANCE_REST_BASE}/fapi/v1/klines",
        {"symbol": symbol, "interval": base_interval, "limit": upstream_limit},
    )
    bars = _parse_binance_klines(payload)
    bars = _aggregate_bars(bars, seconds)[-requested:] if interval == "10m" else bars[-requested:]
    return _binance_proxy_payload(
        asset,
        interval,
        bars,
        history_mode="RECENT_WINDOW",
        history_complete=False,
        page_count=1,
    )


def fetch_binance_proxy_history(asset: str, interval: str, *, page_limit: int = 1500) -> dict:
    """Fetch all currently available Binance proxy kline history back to listing.

    Binance's REST endpoint is paginated. We walk backwards with endTime until
    the provider returns fewer than one full page. This is used for chart
    history only; the realtime WebSocket remains the current-bar source.
    """
    asset = _asset(asset)
    seconds = _seconds(interval)
    cache_key = (asset, interval)
    cached = _PROXY_HISTORY_CACHE.get(cache_key)
    if cached:
        recent = fetch_binance_proxy_bars(asset, interval, 1500)
        merged = {bar["event_time"]: bar for bar in cached.get("bars", [])}
        for bar in recent.get("bars", []):
            merged[bar["event_time"]] = bar
        bars = [merged[key] for key in sorted(merged)]
        refreshed = _binance_proxy_payload(
            asset,
            interval,
            bars,
            history_mode="PROVIDER_MAX_AVAILABLE_FROM_LISTING",
            history_complete=bool(cached.get("history_complete")),
            page_count=int(cached.get("history_page_count") or 0),
        )
        _PROXY_HISTORY_CACHE[cache_key] = refreshed
        return refreshed

    symbol = BINANCE_PROXY_SYMBOLS.get(asset)
    if not symbol:
        raise MarketDataError(f"BINANCE_PROXY_NOT_CONFIGURED:{asset}")
    base_interval = BINANCE_INTERVALS[interval]
    limit = max(1, min(int(page_limit), 1500))
    request_limit = 1500 if interval == "10m" else limit

    collected: dict[str, dict] = {}
    end_time_ms: int | None = None
    page_count = 0
    previous_first_ms: int | None = None
    complete = False

    while True:
        params: dict[str, object] = {
            "symbol": symbol,
            "interval": base_interval,
            "limit": request_limit,
        }
        if end_time_ms is not None:
            params["endTime"] = end_time_ms
        payload = _http_json(f"{BINANCE_REST_BASE}/fapi/v1/klines", params)
        if not isinstance(payload, list):
            raise MarketDataError("BINANCE_PROXY_INVALID_RESPONSE")
        page_count += 1
        if not payload:
            complete = True
            break

        parsed = _parse_binance_klines(payload)
        for bar in parsed:
            collected[bar["event_time"]] = bar

        try:
            first_ms = int(payload[0][0])
        except (IndexError, TypeError, ValueError):
            break

        if previous_first_ms is not None and first_ms >= previous_first_ms:
            break
        previous_first_ms = first_ms

        if len(payload) < request_limit:
            complete = True
            break
        end_time_ms = first_ms - 1

    bars = [collected[key] for key in sorted(collected)]
    if interval == "10m":
        bars = _aggregate_bars(bars, seconds)

    result = _binance_proxy_payload(
        asset,
        interval,
        bars,
        history_mode="PROVIDER_MAX_AVAILABLE_FROM_LISTING",
        history_complete=complete,
        page_count=page_count,
    )
    _PROXY_HISTORY_CACHE[cache_key] = result
    return result


@dataclass
class ProxyBarBuilder:
    asset: str
    symbol: str
    interval: str
    current: dict | None = None
    bucket: int | None = None
    volume_bucket: int | None = None
    trade_volume: float = 0.0

    def _bucket(self, event_time: datetime, received_at: datetime) -> int:
        if event_time.tzinfo is None or received_at.tzinfo is None:
            raise MarketDataError("PROXY_TIMESTAMP_MUST_BE_TIMEZONE_AWARE")
        if self.interval == "1W":
            utc = event_time.astimezone(timezone.utc)
            monday = utc.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=utc.weekday())
            return int(monday.timestamp())
        seconds = _seconds(self.interval)
        return int(event_time.timestamp()) // seconds * seconds

    def accept(self, event_time: datetime, price: float, size: float, received_at: datetime) -> dict:
        """Backward-compatible trade-tick builder used by existing tests/tools."""
        if not all(isfinite(value) for value in (price, size)) or size < 0:
            raise MarketDataError("INVALID_PROXY_TICK")
        bucket = self._bucket(event_time, received_at)
        if self.current is None or bucket != self.bucket:
            self.current = {
                "event_time": datetime.fromtimestamp(bucket, timezone.utc).isoformat(),
                "open": price, "high": price, "low": price, "close": price,
                "volume": size,
            }
            self.bucket = bucket
        else:
            self.current["high"] = max(float(self.current["high"]), price)
            self.current["low"] = min(float(self.current["low"]), price)
            self.current["close"] = price
            self.current["volume"] = float(self.current["volume"]) + size
        return dict(self.current)

    def add_trade_volume(self, event_time: datetime, size: float, received_at: datetime) -> dict | None:
        """Accumulate Binance proxy trade volume without contaminating mark-price OHLC."""
        if not isfinite(size) or size < 0:
            raise MarketDataError("INVALID_PROXY_TRADE_SIZE")
        bucket = self._bucket(event_time, received_at)
        if self.volume_bucket != bucket:
            self.volume_bucket = bucket
            self.trade_volume = 0.0
        self.trade_volume += size
        if self.current is not None and self.bucket == bucket:
            self.current["volume"] = self.trade_volume
            return dict(self.current)
        return None

    def accept_mark(self, event_time: datetime, price: float, received_at: datetime) -> dict:
        """Use 1s mark price for realtime proxy OHLC; trade stream supplies volume only."""
        if not isfinite(price):
            raise MarketDataError("INVALID_PROXY_MARK_PRICE")
        bucket = self._bucket(event_time, received_at)
        volume = self.trade_volume if self.volume_bucket == bucket else 0.0
        if self.current is None or bucket != self.bucket:
            self.current = {
                "event_time": datetime.fromtimestamp(bucket, timezone.utc).isoformat(),
                "open": price, "high": price, "low": price, "close": price,
                "volume": volume,
            }
            self.bucket = bucket
        else:
            self.current["high"] = max(float(self.current["high"]), price)
            self.current["low"] = min(float(self.current["low"]), price)
            self.current["close"] = price
            self.current["volume"] = volume
        return dict(self.current)


def _binance_combined_url(symbol: str) -> str:
    name = symbol.lower()
    return (
        f"{BINANCE_WS_BASE}/stream?streams="
        f"{name}@markPrice@1s/{name}@aggTrade"
    )


def _proxy_message(asset: str, interval: str, symbol: str, event_time: datetime, received_at: datetime, bar: dict) -> dict:
    return {
        "type": "bar", "asset": asset, "interval": interval,
        "provider": "Binance Futures TradFi", "symbol": symbol,
        "source_role": "REALTIME_TRADFI_PROXY_NOT_CME",
        "actual_contract": False, "proxy": True, "realtime_claim": True,
        "cme_realtime_claim": False,
        "price_role": "BINANCE_MARK_PRICE_REALTIME_PROXY_NOT_CME",
        "volume_role": "PROXY_CONTRACT_VOLUME_NOT_CME_VOLUME",
        "source_timestamp": event_time.isoformat(),
        "received_at": received_at.isoformat(),
        "bar": bar,
    }


async def stream_binance_proxy(asset: str, interval: str) -> AsyncIterator[dict]:
    asset = _asset(asset)
    _seconds(interval)
    symbol = BINANCE_PROXY_SYMBOLS.get(asset)
    if not symbol:
        raise MarketDataError(f"BINANCE_PROXY_NOT_CONFIGURED:{asset}")
    builder = ProxyBarBuilder(asset=asset, symbol=symbol, interval=interval)
    url = _binance_combined_url(symbol)
    async with websockets.connect(url, ping_interval=20, ping_timeout=20, close_timeout=5) as upstream:
        async for raw in upstream:
            envelope = json.loads(raw)
            message = envelope.get("data", envelope) if isinstance(envelope, dict) else {}
            event = message.get("e")
            received_at = datetime.now(timezone.utc)

            if event == "markPriceUpdate":
                try:
                    price = float(message["p"])
                    stamp = int(message["E"])
                except (KeyError, TypeError, ValueError):
                    continue
                event_time = datetime.fromtimestamp(stamp / 1000, timezone.utc)
                bar = builder.accept_mark(event_time, price, received_at)
                yield _proxy_message(asset, interval, symbol, event_time, received_at, bar)
                continue

            if event == "aggTrade":
                try:
                    size = float(message["q"])
                    stamp = int(message.get("T") or message["E"])
                except (KeyError, TypeError, ValueError):
                    continue
                event_time = datetime.fromtimestamp(stamp / 1000, timezone.utc)
                bar = builder.add_trade_volume(event_time, size, received_at)
                if bar is not None:
                    yield _proxy_message(asset, interval, symbol, event_time, received_at, bar)
