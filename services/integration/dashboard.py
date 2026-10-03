"""Descriptive dashboard summaries over governed scalar series."""
from __future__ import annotations
from datetime import datetime, timezone
from statistics import mean, pstdev
from services.api.macro import series_envelope, regime_payload
from services.api.registry import MACRO_SERIES


def scalar_metrics(dataset):
    envelope=series_envelope(dataset).model_dump(mode="json")
    points=(envelope.get("payload") or {}).get("points", [])
    values=[p["value"] for p in points[-252:]]
    latest=values[-1] if values else None
    change=values[-1]-values[-2] if len(values)>1 else None
    deviation=pstdev(values) if len(values)>1 else 0
    return {"dataset_id":dataset,"value":latest,"change":change,
        "direction":"상승" if change is not None and change>0 else "하락" if change is not None and change<0 else "보합" if change==0 else "확인 불가",
        "z_score":(latest-mean(values))/deviation if deviation else None,
        "percentile":sum(x<=latest for x in values)/len(values) if values else None,
        "history":points[-252:],"source":envelope["provider"],"source_role":envelope["source_role"],
        "source_timestamp":envelope["event_time"],"received_at":envelope["received_at"],
        "age_seconds":envelope["observed_delay_seconds"],"freshness_status":envelope["freshness_status"],
        "realtime_claim":False,"interpretation_ko":"최근 최대 252개 관측값의 기술통계이며 자산 방향을 확정하지 않습니다."}


def macro_detail():
    groups={"물가":["CPIAUCNS","CPILFENS","PCEPI","PCEPILFE","T10YIE"],"성장":["GDPC1","ISM_MFG","ISM_SVC"],"고용":["UNRATE","ICSA"],
        "금리":["DGS2","DGS5","DGS10","DGS30","DFII10","T10Y2Y","T10Y3M"],
        "유동성":["WALCL","RRPONTSYD","WTREGEN"],"금융여건·시장위험":["BAMLH0A0HYM2","DXY","VIX","VXN"]}
    blocks={name:[scalar_metrics(dataset) for dataset in datasets] for name,datasets in groups.items()}
    long=next(x for x in blocks["금리"] if x["dataset_id"]=="DGS30")
    short=next(x for x in blocks["금리"] if x["dataset_id"]=="DGS5")
    rhs={p["event_time"]:p["value"] for p in short["history"]}
    history=[{"event_time":p["event_time"],"value":p["value"]-rhs[p["event_time"]]} for p in long["history"] if p["event_time"] in rhs]
    values=[p["value"] for p in history];last=values[-1] if values else None
    change=values[-1]-values[-2] if len(values)>1 else None
    sd=pstdev(values) if len(values)>1 else 0
    blocks["금리"].append({**long,"dataset_id":"5s30s (DGS30 − DGS5)","value":last,"change":change,
        "direction":"상승" if change is not None and change>0 else "하락" if change is not None and change<0 else "보합" if change==0 else "확인 불가",
        "z_score":(last-mean(values))/sd if sd else None,"percentile":sum(v<=last for v in values)/len(values) if values else None,
        "history":history,"source_role":"DERIVED_MATCHED_DATE_YIELD_SPREAD","source_timestamp":history[-1]["event_time"] if history else None})
    return {"blocks":blocks,
            "regime":regime_payload(),"statistics_policy":"DESCRIPTIVE_LAST_252_OBSERVATIONS_NOT_MODEL_INPUT_CHANGE"}


def topbar():
    missing={"value":None,"source":None,"source_role":"ACTUAL_CURRENT_CONTRACT","source_timestamp":None,"received_at":None,"age_seconds":None,"freshness_status":"UNAVAILABLE","realtime_claim":False}
    return {"quotes":{a:dict(missing) for a in ["NQ","GC","SI","CL","NG"]},
            "context":{x:scalar_metrics(x) for x in ["DGS2","DGS10","DXY","VIX"]},
            "regime":regime_payload(),"next_verified_event":None,"future_schedule_status":"FUTURE_EVENT_COVERAGE_INCOMPLETE"}


def data_status():
    from services.runtime.store import RuntimeStateStore
    from services.runtime.scheduler import SCHEDULES
    store=RuntimeStateStore();rows=[]
    for provider in ["fred","eia","cftc","sec"]:
        for record in store.list_provider(provider):
            date=record.get("latest_observation_date") or record.get("latest_observation_period")
            if not date and record.get("records"): date=record["records"][-1].get("report_date")
            rows.append({"dataset_id":record["dataset_id"],"source":provider,"source_role":record.get("source_role"),
                         "source_timestamp":date,"received_at":record.get("retrieved_at"),"last_successful_update":record.get("last_successful_update"),
                         "realtime_claim":False,"source_time_precision":"OBSERVATION_DATE_OR_PERIOD_NOT_RELEASE_TIME"})
    return {"datasets":rows,"automatic_update_intervals_seconds":{k:v.interval_seconds for k,v in SCHEDULES.items()},
            "actual_futures_provider":"NOT_CONNECTED","futures_options":"ENTITLEMENT_REQUIRED","future_events":"FUTURE_EVENT_COVERAGE_INCOMPLETE"}
