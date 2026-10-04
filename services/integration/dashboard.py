"""Descriptive dashboard summaries over governed scalar series."""
from __future__ import annotations
from datetime import datetime, timezone
from statistics import mean, pstdev
from services.api.macro import series_envelope, regime_payload
from services.api.registry import MACRO_SERIES
from services.integration.live_analysis import operational_regime_overlay
from services.runtime.market import market_record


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
            "regime":regime_payload(),"operational_regime":operational_regime_overlay(),
            "statistics_policy":"DESCRIPTIVE_LAST_252_OBSERVATIONS_NOT_MODEL_INPUT_CHANGE"}


def topbar():
    from services.calendar.service import calendar_payload
    from services.runtime.store import RuntimeStateStore
    calendar=calendar_payload();store=RuntimeStateStore()
    quotes={}
    for asset in ["NQ","GC","SI","CL","NG"]:
        record=market_record(store,asset)
        quotes[asset]={
            "value":record.get("price") if record else None,
            "change":record.get("change") if record else None,
            "change_pct":record.get("change_pct") if record else None,
            "source":record.get("provider") if record else None,
            "source_role":record.get("source_role") if record else "ACTUAL_CURRENT_CONTRACT_PROVIDER_REQUIRED",
            "source_timestamp":record.get("source_timestamp") if record else None,
            "received_at":record.get("retrieved_at") if record else None,
            "age_seconds":None,"freshness_status":"AUXILIARY" if record else "UNAVAILABLE",
            "realtime_claim":False,"actual_contract":False,
        }
    return {"quotes":quotes,
            "context":{x:scalar_metrics(x) for x in ["DGS2","DGS10","DXY","VIX"]},
            "regime":operational_regime_overlay(),"frozen_regime_reference":regime_payload(),
            "next_verified_event":calendar["next_verified_high_event"],"provider_summary":provider_summary(),
            "future_schedule_status":calendar.get("future_schedule_status")}


def data_status():
    from services.integration.automation import automation_audit
    from services.runtime.store import RuntimeStateStore
    from services.runtime.scheduler import SCHEDULES
    from services.runtime.automation_status import canonical_automation_status
    store=RuntimeStateStore();rows=[]
    for provider in ["fred","eia","cftc","sec","sec_summary","market","fast_market","universe","yahoo","noaa","regime"]:
        for record in store.list_provider(provider):
            date=record.get("source_timestamp") or record.get("latest_observation_date") or record.get("latest_observation_period") or record.get("effective_date")
            if not date and record.get("records"): date=record["records"][-1].get("report_date")
            rows.append({"dataset_id":record["dataset_id"],"source":provider,"source_role":record.get("source_role"),
                         "source_timestamp":date,"received_at":record.get("retrieved_at") or record.get("recorded_at"),"last_successful_update":record.get("last_successful_update"),
                         "realtime_claim":bool(record.get("realtime_claim",False)),"cme_realtime_claim":bool(record.get("cme_realtime_claim",False)),
                         "source_time_precision":"PROVIDER_TIMESTAMP" if record.get("source_timestamp") else "OBSERVATION_DATE_OR_PERIOD_NOT_RELEASE_TIME"})
    from services.calendar.future import schedule_state
    _,sources=schedule_state()
    attempts=[{**p,"source_timestamp":p.get("source_timestamp") or next((r["source_timestamp"] for r in rows if r["source"]==p.get("provider") and r["dataset_id"]==p.get("dataset_id")),None)} for p in store.list_provider("health")]
    return {"datasets":rows,"provider_summary":provider_summary(),"provider_attempts":attempts,"calendar_sources":sources,
            "automation_contract":canonical_automation_status(store),
            "automatic_update_intervals_seconds":{k:v.interval_seconds for k,v in SCHEDULES.items()},
            "automation_audit":automation_audit(),"actual_futures_provider":"NOT_CONNECTED",
            "futures_options":"ENTITLEMENT_REQUIRED","future_events":"AUTOMATIC_VERIFIED_COVERAGE_WITH_EXPLICIT_SOURCE_STATUS"}


def provider_summary():
    from services.api.providers import provider_registry
    from services.runtime.store import RuntimeStateStore
    from services.calendar.future import schedule_state
    store=RuntimeStateStore();_,sources=schedule_state()
    now=datetime.now(timezone.utc);output=[]
    for p in provider_registry():
        healthy=p.connection_status=="SUCCESS" and p.last_success is not None and (now-p.last_success).total_seconds()<172800
        output.append({"provider_id":p.provider_id,"provider":p.provider_name,"status":"SUCCESS" if healthy else p.connection_status,"operational":healthy})
    for source in sources:
        output.append({"provider_id":source["source_id"],"calendar":True,"provider":source["provider"],"status":source["status"],"operational":source.get("record_origin")=="RUNTIME" and source.get("last_successful_update") is not None and source["freshness_status"]!="STALE" and source["status"] in {"VERIFIED_FUTURE_SCHEDULE","VERIFIED_NO_FUTURE_SCHEDULE"}})
    aux=store.read("yahoo","DXY")
    output.append({"provider_id":"yahoo_context","provider":"Yahoo 보조 달러지수","operational":bool(aux and (now-datetime.fromisoformat(aux["last_successful_update"])).total_seconds()<172800),"status":"SUCCESS" if aux else "PROVIDER_UNAVAILABLE"})
    return output
