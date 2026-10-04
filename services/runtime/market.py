"""Automatic auxiliary market context for current dashboard analysis.

Yahoo continuous futures/index symbols are deliberately classified as auxiliary:
they are not exchange-entitled CME contract quotes and never receive a realtime claim.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import quote

from services.calendar.sources import fetch

MARKET_SYMBOLS = {
    "NQ": "NQ=F",
    "GC": "GC=F",
    "SI": "SI=F",
    "CL": "CL=F",
    "NG": "NG=F",
    "ES": "ES=F",
    "HG": "HG=F",
    "DXY": "DX-Y.NYB",
    "VIX": "^VIX",
    "VXN": "^VXN",
    "QQQ": "QQQ",
}


class YahooMarketContextAdapter:
    provider_id = "market"
    endpoint = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"

    def fetch(self, key: str) -> dict:
        symbol = MARKET_SYMBOLS[key]
        text = fetch(
            self.endpoint.format(symbol=quote(symbol, safe="")),
            {
                "range": "10y",
                "interval": "1d",
                "includePrePost": "false",
                "events": "div,splits",
            },
        )
        raw = json.loads(text)
        result = ((raw.get("chart") or {}).get("result") or [None])[0]
        if not result:
            raise ValueError(f"YAHOO_MARKET_NO_RESULT:{key}")
        timestamps = result.get("timestamp") or []
        quote_rows = ((result.get("indicators") or {}).get("quote") or [{}])[0]
        opens = quote_rows.get("open") or []
        highs = quote_rows.get("high") or []
        lows = quote_rows.get("low") or []
        closes = quote_rows.get("close") or []
        volumes = quote_rows.get("volume") or []
        bars = []
        for index, stamp in enumerate(timestamps):
            values = []
            for series in (opens, highs, lows, closes):
                values.append(series[index] if index < len(series) else None)
            if stamp is None or any(value is None for value in values):
                continue
            event_time = datetime.fromtimestamp(int(stamp), timezone.utc)
            volume = volumes[index] if index < len(volumes) else None
            bars.append(
                {
                    "event_time": event_time.isoformat(),
                    "open": float(values[0]),
                    "high": float(values[1]),
                    "low": float(values[2]),
                    "close": float(values[3]),
                    "volume": float(volume) if volume is not None else None,
                }
            )
        if not bars:
            raise ValueError(f"YAHOO_MARKET_NO_VALID_BARS:{key}")
        meta = result.get("meta") or {}
        latest_close = bars[-1]["close"]
        current = meta.get("regularMarketPrice")
        price = float(current) if current is not None else latest_close
        previous = meta.get("chartPreviousClose")
        if previous is None and len(bars) > 1:
            previous = bars[-2]["close"]
        previous = float(previous) if previous is not None else None
        source_stamp = meta.get("regularMarketTime")
        source_time = (
            datetime.fromtimestamp(int(source_stamp), timezone.utc)
            if source_stamp
            else datetime.fromisoformat(bars[-1]["event_time"])
        )
        retrieved = datetime.now(timezone.utc)
        return {
            "schema_version": "1.0",
            "dataset_id": f"{key}_AUTO_AUX",
            "asset": key,
            "symbol": symbol,
            "provider": "Yahoo Finance",
            "source_role": "AUXILIARY_CONTINUOUS_MARKET_CONTEXT",
            "historical_or_current": "CURRENT_AUXILIARY_CONTEXT",
            "actual_contract": False,
            "realtime_claim": False,
            "price": price,
            "previous_close": previous,
            "change": price - previous if previous is not None else None,
            "change_pct": (price / previous - 1.0) if previous else None,
            "source_timestamp": source_time.isoformat(),
            "latest_observation_date": source_time.date().isoformat(),
            "retrieved_at": retrieved.isoformat(),
            "last_successful_update": retrieved.isoformat(),
            "freshness_status": "AUXILIARY",
            "data_quality_status": "CURRENT_AUXILIARY_PROXY_NOT_EXCHANGE_ENTITLED",
            "bar_interval": "1d",
            "latest_bar_completion_status": "PROVIDER_DAILY_BAR_MAY_BE_INCOMPLETE",
            "bars": bars[-3000:],
            "limitations": [
                "Yahoo 연속선물/지수 보조 컨텍스트이며 실제 선택 CME 계약 시세가 아닙니다.",
                "실시간 권한을 주장하지 않으며 주문·손절·계약수 산출 기준가격으로 사용하지 않습니다.",
                "당일 일봉은 공급자 시각 기준 장중 미완성 봉일 수 있습니다.",
            ],
        }


def market_record(store, key: str) -> dict | None:
    return store.read("market", f"{key}_AUTO_AUX")
