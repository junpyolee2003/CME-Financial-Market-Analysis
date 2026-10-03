"""Asset-agnostic adapter around the frozen common Python technical engine."""
from __future__ import annotations

from pathlib import Path
from functools import lru_cache
import json
from typing import Any

import pandas as pd

from src.market.technical import calculate_technical_features,normalize_bars
from services.api.registry import ROOT

SYMBOLS={"NQ":"NQ_F","GC":"GC_F","SI":"SI_F","CL":"CL_F","NG":"NG_F"}


def auxiliary_bars(asset: str) -> pd.DataFrame:
    asset=asset.upper(); path=ROOT/f"data/raw/yfinance/{SYMBOLS[asset]}_continuous_aux.csv"
    frame=pd.read_csv(path,encoding="utf-8-sig")
    frame=frame.loc[frame[["Open","High","Low","Close"]].ge(0).all(axis=1)].copy()
    return normalize_bars(frame,asset=asset,symbol=f"{asset}=F",contract="CONTINUOUS",provider="Yahoo auxiliary",
        source_role="CONTINUOUS_RESEARCH_SERIES",adjustment_method="PROVIDER_CONTINUOUS",continuous_or_actual_contract="CONTINUOUS_AUXILIARY",
        freshness_status="AUXILIARY",invalid_ohlc_policy="EXCLUDE_WITH_AUDIT")


@lru_cache(maxsize=5)
def technical_state(asset: str) -> dict[str,Any]:
    bars=auxiliary_bars(asset); result=calculate_technical_features(bars,interval="1D")
    latest=result["indicators"].iloc[-1]
    keys=["Close","MA5","MA20","MA50","MA100","MA200","RSI14","MACD","MACD_signal","MACD_histogram","ATR14","ATR_pct","BB_middle","BB_upper","BB_lower","BB_width","realized_vol_20d","relative_volume","trend_state","breakout_state"]
    values={key:_value(latest.get(key)) for key in keys}
    return {"asset":asset.upper(),"as_of":latest["timestamp"].isoformat(),"interval":"1D","provider":"Yahoo auxiliary","source_role":"CONTINUOUS_RESEARCH_SERIES",
        "historical_or_current":"HISTORICAL_RESEARCH_EVIDENCE","freshness_status":"AUXILIARY","valid_for_actual_contract_execution":False,"indicators":values,
        "system_overlays":{"source":"SYSTEM_GENERATED","as_of":latest["timestamp"].isoformat(),"structures":json.loads(result["structures"].to_json(orient="records",date_format="iso")),"trendlines":json.loads(result["trendlines"].to_json(orient="records",date_format="iso")),"fibonacci":result["fibonacci"],"patterns":json.loads(result["chart_patterns"].to_json(orient="records",date_format="iso"))},
        "limitations":["연속선물 보조 연구계열이며 실제 현재 계약 체결 상태가 아닙니다.","장중 계산이 아니며 방향 예측을 주장하지 않습니다."]}


def _value(value):
    if value is None or pd.isna(value): return None
    return value.item() if hasattr(value,"item") else value
