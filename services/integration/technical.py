"""Automatic technical context over current auxiliary market data.

Tracked continuous research bars remain available through the research chart API,
but never silently populate this operational component.
"""
from __future__ import annotations

import json
from typing import Any

import pandas as pd

from src.market.technical import calculate_technical_features, normalize_bars
from services.api.registry import ROOT
from services.runtime.store import RuntimeStateStore

SYMBOLS={"NQ":"NQ_F","GC":"GC_F","SI":"SI_F","CL":"CL_F","NG":"NG_F"}


def auxiliary_bars(asset: str) -> pd.DataFrame:
    asset=asset.upper(); path=ROOT/f"data/raw/yfinance/{SYMBOLS[asset]}_continuous_aux.csv"
    frame=pd.read_csv(path,encoding="utf-8-sig")
    frame=frame.loc[frame[["Open","High","Low","Close"]].ge(0).all(axis=1)].copy()
    return normalize_bars(frame,asset=asset,symbol=f"{asset}=F",contract="CONTINUOUS",provider="Yahoo auxiliary",
        source_role="CONTINUOUS_RESEARCH_SERIES",adjustment_method="PROVIDER_CONTINUOUS",continuous_or_actual_contract="CONTINUOUS_AUXILIARY",
        freshness_status="AUXILIARY",invalid_ohlc_policy="EXCLUDE_WITH_AUDIT")


def operational_bars(asset: str) -> pd.DataFrame:
    asset=asset.upper()
    record=RuntimeStateStore().read("market",f"{asset}_AUTO_AUX")
    if not record or not record.get("bars"):
        raise ValueError("AUTOMATIC_MARKET_CONTEXT_UNAVAILABLE")
    frame=pd.DataFrame(record["bars"]).rename(columns={
        "event_time":"timestamp","open":"Open","high":"High","low":"Low","close":"Close","volume":"Volume"
    })
    return normalize_bars(frame,asset=asset,symbol=record.get("symbol") or f"{asset}=F",contract="CONTINUOUS",
        provider="Yahoo Finance automatic auxiliary",source_role="AUXILIARY_CONTINUOUS_MARKET_CONTEXT",
        adjustment_method="PROVIDER_CONTINUOUS",continuous_or_actual_contract="CONTINUOUS_AUXILIARY",
        freshness_status="AUXILIARY",invalid_ohlc_policy="EXCLUDE_WITH_AUDIT")


def technical_state(asset: str) -> dict[str,Any]:
    asset=asset.upper()
    try:
        bars=operational_bars(asset)
        provider="Yahoo Finance automatic auxiliary"
        role="AUXILIARY_CONTINUOUS_MARKET_CONTEXT"
        state_class="CURRENT_OPERATIONAL_STATE"
        automatic="IMPLEMENTED_15_MINUTE_MARKET_REFRESH"
        limitations=["자동 갱신 연속선물 보조 컨텍스트이며 실제 선택 CME 계약 시세가 아닙니다.","당일 일봉은 장중 미완성일 수 있으며 체결 신호나 주문 기준가격으로 사용하지 않습니다."]
    except ValueError:
        return {"asset":asset,"as_of":None,"interval":"1D","provider":"Yahoo Finance automatic auxiliary",
            "source_role":"AUXILIARY_CONTINUOUS_MARKET_CONTEXT","historical_or_current":"UNAVAILABLE",
            "freshness_status":"UNAVAILABLE","automatic_update_status":"AWAITING_AUTOMATIC_MARKET_REFRESH",
            "bar_completion_status":"UNAVAILABLE","valid_for_actual_contract_execution":False,"indicators":{},
            "system_overlays":{},"frozen_research_view_available":True,
            "frozen_research_dataset_id":f"{asset}_CONTINUOUS_RESEARCH",
            "limitations":["자동 AUTO_AUX 시장 수집이 없어 운영 기술분석을 계산하지 않았습니다.",
                "동결 연속선물 연구계열은 별도 HISTORICAL_RESEARCH 보기에서만 사용할 수 있습니다."]}
    result=calculate_technical_features(bars,interval="1D")
    latest=result["indicators"].iloc[-1]
    keys=["Close","MA5","MA20","MA50","MA100","MA200","RSI14","MACD","MACD_signal","MACD_histogram","ATR14","ATR_pct","BB_middle","BB_upper","BB_lower","BB_width","realized_vol_20d","relative_volume","trend_state","breakout_state","range_state","volatility_state","compression_expansion_state","MA_ordering"]
    values={key:_value(latest.get(key)) for key in keys}
    return {"asset":asset,"as_of":latest["timestamp"].isoformat(),"interval":"1D","provider":provider,"source_role":role,
        "historical_or_current":state_class,"freshness_status":"AUXILIARY","automatic_update_status":automatic,
        "bar_completion_status":"PROVIDER_DAILY_BAR_MAY_BE_INCOMPLETE" if state_class=="CURRENT_OPERATIONAL_STATE" else "TRACKED_HISTORICAL_DAILY_BAR",
        "valid_for_actual_contract_execution":False,"indicators":values,
        "system_overlays":{"source":"SYSTEM_GENERATED","as_of":latest["timestamp"].isoformat(),
            "structures":json.loads(result["structures"].to_json(orient="records",date_format="iso")),
            "trendlines":json.loads(result["trendlines"].to_json(orient="records",date_format="iso")),
            "fibonacci":result["fibonacci"],
            "patterns":json.loads(result["chart_patterns"].to_json(orient="records",date_format="iso"))},
        "limitations":limitations}


def _value(value):
    if value is None or pd.isna(value): return None
    return value.item() if hasattr(value,"item") else value
