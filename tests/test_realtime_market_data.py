from datetime import datetime, timezone

import pytest

from services.runtime.market_data import (
    BINANCE_PROXY_SYMBOLS,
    BINANCE_WS_BASE,
    INTERVAL_SECONDS,
    MarketDataError,
    ProxyBarBuilder,
    _aggregate_bars,
    market_data_sources,
)


def test_market_source_contract_separates_actual_and_proxy(monkeypatch):
    monkeypatch.delenv("MASSIVE_API_KEY", raising=False)
    payload = market_data_sources("NQ")
    sources = {item["id"]: item for item in payload["sources"]}
    assert sources["massive"]["actual_contract"] is True
    assert sources["massive"]["realtime_claim"] is False
    assert sources["massive"]["configured"] is False
    assert sources["binance_proxy"]["symbol"] == "QQQUSDT"
    assert sources["binance_proxy"]["actual_contract"] is False
    assert sources["binance_proxy"]["realtime_claim"] is True
    assert sources["binance_proxy"]["cme_realtime_claim"] is False


def test_supported_intraday_intervals_include_ten_minutes():
    assert INTERVAL_SECONDS["1m"] == 60
    assert INTERVAL_SECONDS["5m"] == 300
    assert INTERVAL_SECONDS["10m"] == 600
    assert INTERVAL_SECONDS["15m"] == 900
    assert INTERVAL_SECONDS["4h"] == 14400


def test_proxy_bar_builder_updates_current_bar_without_gap_filling():
    builder = ProxyBarBuilder("NQ", BINANCE_PROXY_SYMBOLS["NQ"], "10m")
    t0 = datetime(2026, 10, 5, 0, 1, tzinfo=timezone.utc)
    first = builder.accept(t0, 100.0, 2.0, t0)
    second = builder.accept(t0.replace(minute=8), 102.0, 3.0, t0.replace(minute=8))
    third = builder.accept(t0.replace(minute=21), 99.0, 1.0, t0.replace(minute=21))
    assert first["open"] == 100
    assert second["high"] == 102 and second["volume"] == 5
    assert third["open"] == third["close"] == 99
    assert third["event_time"].endswith("+00:00")


def test_aggregate_bars_builds_ten_minute_bars_without_synthetic_intervals():
    rows = [
        {"event_time": "2026-10-05T00:00:00+00:00", "open": 10, "high": 12, "low": 9, "close": 11, "volume": 2},
        {"event_time": "2026-10-05T00:05:00+00:00", "open": 11, "high": 13, "low": 10, "close": 12, "volume": 3},
        {"event_time": "2026-10-05T00:20:00+00:00", "open": 15, "high": 16, "low": 14, "close": 15, "volume": 4},
    ]
    out = _aggregate_bars(rows, 600)
    assert len(out) == 2
    assert out[0]["open"] == 10 and out[0]["close"] == 12
    assert out[0]["high"] == 13 and out[0]["volume"] == 5
    assert out[1]["open"] == 15


def test_unknown_asset_is_rejected():
    with pytest.raises(MarketDataError):
        market_data_sources("QQQ")


def test_binance_market_stream_uses_routed_market_endpoint():
    assert BINANCE_WS_BASE.endswith("/market")
