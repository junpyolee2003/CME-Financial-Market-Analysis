from datetime import datetime, timezone

import pytest

from services.runtime.fast_market import compute_fast_market_overlay
from services.runtime.market_data import (
    BINANCE_PROXY_SYMBOLS,
    BINANCE_WS_BASE,
    INTERVAL_SECONDS,
    MarketDataError,
    ProxyBarBuilder,
    _aggregate_bars,
    _binance_combined_url,
    market_data_sources,
    fetch_binance_proxy_history,
    _PROXY_HISTORY_CACHE,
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


def test_mark_price_drives_ohlc_and_trade_stream_only_updates_volume():
    builder = ProxyBarBuilder("NQ", BINANCE_PROXY_SYMBOLS["NQ"], "1m")
    t0 = datetime(2026, 10, 5, 0, 1, tzinfo=timezone.utc)
    first = builder.accept_mark(t0, 100.0, t0)
    volume = builder.add_trade_volume(t0.replace(second=1), 3.5, t0.replace(second=1))
    second = builder.accept_mark(t0.replace(second=2), 101.0, t0.replace(second=2))
    assert first["open"] == first["close"] == 100
    assert volume is not None and volume["volume"] == 3.5
    assert volume["close"] == 100
    assert second["high"] == 101 and second["close"] == 101
    assert second["volume"] == 3.5


def test_combined_stream_contains_mark_price_and_aggregate_trade():
    url = _binance_combined_url("QQQUSDT")
    assert "/market/stream?streams=" in url
    assert "qqqusdt@markPrice@1s" in url
    assert "qqqusdt@aggTrade" in url



def test_fast_market_overlay_is_descriptive_proxy_not_execution_signal():
    start = datetime(2026, 10, 5, 0, 0, tzinfo=timezone.utc)
    rows = []
    for i in range(600):
        price = 100.0 + i * 0.1
        rows.append({
            "event_time": start.replace(second=0).timestamp() + i * 60,
            "open": price - 0.05,
            "high": price + 0.05,
            "low": price - 0.1,
            "close": price,
            "volume": 100.0 + i,
        })
    for row in rows:
        row["event_time"] = datetime.fromtimestamp(row["event_time"], timezone.utc).isoformat()
    overlay = compute_fast_market_overlay("NQ", rows)
    assert overlay["directional_state"] == "BULLISH_INTRADAY"
    assert overlay["actual_contract"] is False
    assert overlay["cme_realtime_claim"] is False
    assert overlay["trade_signal"] is None
    assert overlay["frozen_model_refit_performed"] is False
    assert set(overlay["intervals"]) == {"1m", "5m", "15m"}



def test_proxy_history_walks_back_to_provider_listing(monkeypatch):
    _PROXY_HISTORY_CACHE.clear()

    def row(ms, price):
        return [ms, str(price), str(price + 1), str(price - 1), str(price + 0.5), "10"]

    pages = [
        [row(3000, 30), row(4000, 40), row(5000, 50)],
        [row(1000, 10), row(2000, 20)],
    ]
    calls = []

    def fake_http(url, params):
        calls.append(dict(params))
        return pages[len(calls) - 1]

    monkeypatch.setattr("services.runtime.market_data._http_json", fake_http)
    payload = fetch_binance_proxy_history("NQ", "1m", page_limit=3)

    assert payload["history_mode"] == "PROVIDER_MAX_AVAILABLE_FROM_LISTING"
    assert payload["history_complete"] is True
    assert payload["bar_count"] == 5
    assert payload["history_page_count"] == 2
    assert payload["bars"][0]["open"] == 10
    assert payload["bars"][-1]["open"] == 50
    assert "endTime" not in calls[0]
    assert calls[1]["endTime"] == 2999



def test_proxy_weekly_live_bucket_starts_monday_utc():
    builder = ProxyBarBuilder("NQ", BINANCE_PROXY_SYMBOLS["NQ"], "1W")
    event_time = datetime(2026, 10, 9, 12, 34, tzinfo=timezone.utc)  # Friday
    bar = builder.accept_mark(event_time, 100.0, event_time)
    assert bar["event_time"] == "2026-10-05T00:00:00+00:00"
