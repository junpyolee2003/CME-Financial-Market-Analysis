"""Chart registry adapters for automatic auxiliary and frozen research data."""
from __future__ import annotations

from fastapi import HTTPException
import pandas as pd

from services.integration.technical import auxiliary_bars, operational_bars
from services.runtime.market import market_record
from services.runtime.store import RuntimeStateStore
from .macro import series_envelope
from .registry import INDICATORS, asset_chart_registry, macro_chart_registry


def chart_registry_payload() -> dict:
    return {"datasets":[d.model_dump(mode="json") for d in macro_chart_registry()+asset_chart_registry()],
            "indicators":[i.model_dump(mode="json") for i in INDICATORS],
            "drawing_contract":{"source_classes":["SYSTEM_GENERATED","USER_GENERATED"],"drawing_types":["trendline","horizontal_line","vertical_line","parallel_channel","fibonacci","rectangle","measurement","text"],
                "persistent_implementation_status":"BROWSER_LOCAL_TIME_PRICE_ANCHORS"},
            "bar_contract":{"fields":["dataset_id","asset","symbol","contract","interval","event_time","open","high","low","close","volume","provider","source_role","freshness_status","is_actual_contract","is_continuous_research_series","data_quality_status"],"fake_ohlc_allowed":False}}


def _bars_payload(dataset_id: str, asset: str, bars: pd.DataFrame, interval: str, source_role: str, automatic: bool, provenance: dict | None=None) -> dict:
    if interval=="1W":
        indexed=bars.set_index("timestamp")
        bars=indexed.resample("W-FRI").agg({"Open":"first","High":"max","Low":"min","Close":"last","Volume":"sum"}).dropna().reset_index()
    elif interval!="1D":
        raise HTTPException(422,"AUXILIARY_INTERVAL_NOT_AVAILABLE")
    bars=bars.tail(1500)
    provenance=provenance or {}
    return {"dataset_id":dataset_id,"asset":asset,"data_type":"OHLC","interval":interval,
        "source_role":source_role,"provider":provenance.get("provider"),
        "source_timestamp":provenance.get("source_timestamp"),"retrieved_at":provenance.get("retrieved_at"),
        "bar_completion_status":provenance.get("latest_bar_completion_status"),
        "freshness_status":"AUXILIARY","actual_contract":False,"realtime_claim":False,
        "live_label_allowed":False,"automatic_update":automatic,
        "bars":[{"event_time":row.timestamp.isoformat(),"open":float(row.Open),"high":float(row.High),"low":float(row.Low),"close":float(row.Close),
                 "volume":float(row.Volume) if pd.notna(row.Volume) else None} for row in bars.itertuples()]}


def chart_payload(dataset_id: str,start: str | None=None,end: str | None=None,interval: str="1D") -> dict:
    dataset_id=dataset_id.upper()
    if dataset_id.endswith("_AUTO_AUX"):
        asset=dataset_id.split("_")[0]
        if asset not in {"NQ","GC","SI","CL","NG"}: raise HTTPException(404,"UNKNOWN_DATASET")
        try: bars=operational_bars(asset)
        except ValueError: return {"dataset_id":dataset_id,"asset":asset,"data_type":"OHLC","interval":interval,"source_role":"AUXILIARY_CONTINUOUS_MARKET_CONTEXT","freshness_status":"UNAVAILABLE","actual_contract":False,"live_label_allowed":False,"automatic_update":True,"bars":[]}
        if start: bars=bars.loc[bars["timestamp"].ge(_utc(start))]
        if end: bars=bars.loc[bars["timestamp"].le(_utc(end))]
        provenance=market_record(RuntimeStateStore(),asset) or {}
        return _bars_payload(dataset_id,asset,bars,interval,"AUXILIARY_CONTINUOUS_MARKET_CONTEXT",True,provenance)
    if dataset_id.endswith("_CONTINUOUS_RESEARCH"):
        asset=dataset_id.split("_")[0]
        if asset not in {"NQ","GC","SI","CL","NG"}: raise HTTPException(404,"UNKNOWN_DATASET")
        bars=auxiliary_bars(asset)
        if start: bars=bars.loc[bars["timestamp"].ge(_utc(start))]
        if end: bars=bars.loc[bars["timestamp"].le(_utc(end))]
        return _bars_payload(dataset_id,asset,bars,interval,"CONTINUOUS_RESEARCH_SERIES",False)
    envelope=series_envelope(dataset_id).model_dump(mode="json")
    return {"dataset_id":dataset_id,"data_type":"SCALAR","chart_type":"LINE","source_role":envelope["source_role"],"freshness_status":envelope["freshness_status"],"points":(envelope.get("payload") or {}).get("points",[])}


def _utc(value: str) -> pd.Timestamp:
    parsed=pd.Timestamp(value)
    return parsed.tz_localize("UTC") if parsed.tzinfo is None else parsed.tz_convert("UTC")
