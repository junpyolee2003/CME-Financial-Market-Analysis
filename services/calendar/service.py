"""Normalized verified-event calendar; no consensus or future schedule fabrication."""
from __future__ import annotations

import csv
from datetime import datetime,time,timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from services.api.registry import ROOT

SOURCE=ROOT/"data/raw/alfred/release_calendar.csv"
TITLE={"CPIAUCSL":"미국 소비자물가","CPILFESL":"미국 근원 소비자물가","PCEPI":"미국 PCE 물가","PCEPILFE":"미국 근원 PCE 물가","PPIFIS":"미국 생산자물가","PAYEMS":"미국 비농업 고용","UNRATE":"미국 실업률","GDPC1":"미국 실질 GDP","RSAFS":"미국 소매판매","INDPRO":"미국 산업생산","ICSA":"미국 신규 실업수당"}
ROUTING={"CPIAUCSL":["NQ","GC","SI"],"CPILFESL":["NQ","GC","SI"],"PCEPI":["NQ","GC","SI"],"PCEPILFE":["NQ","GC","SI"],"PAYEMS":["NQ","GC","SI"],"UNRATE":["NQ","GC","SI","CL"],"GDPC1":["NQ","GC","SI","CL","NG"],"ICSA":["NQ"]}
CATEGORIES={"ECONOMIC":"경제지표", "MONETARY_POLICY":"통화정책", "EARNINGS":"기업실적", "ENERGY":"에너지", "POSITIONING":"포지셔닝", "FUTURES_OPTIONS":"선물/옵션 시장 구조", "POLITICAL_FISCAL_POLICY":"정치·재정·정책", "GEOPOLITICAL":"지정학/기타"}


def normalize_event(row):
    """Keep date-only/unknown times null; no timestamp inferred from a category."""
    value=dict(row)
    scheduled=value.get("scheduled_at") or value.get("scheduled_time")
    value.update({"scheduled_at":scheduled,"source_timezone":value.get("source_timezone") or value.get("timezone"),
        "announced_at":value.get("announced_at"),"available_at":value.get("available_at"),
        "effective_at":value.get("effective_at"),"result_available_at":value.get("result_available_at"),
        "prior":value.get("prior"),"consensus":value.get("consensus"),"actual":value.get("actual"),
        "revised":value.get("revised"),"surprise":value.get("surprise"),
        "stage":value.get("stage","RELEASE"),"event_subtype":value.get("event_subtype",value.get("event_type")),
        "part6_model_eligibility":value.get("part6_model_eligibility","CONTEXT_ONLY"),"political_direction_mapping":None,
        "historical_evidence":value.get("historical_evidence","analysis/modeling/part6b/event_study_summary.csv"),
        "scenario_model_impact_status":"CONTEXT_ONLY_NO_FROZEN_MODEL_CHANGE"})
    if scheduled:
        parsed=datetime.fromisoformat(scheduled.replace("Z","+00:00"))
        if parsed.tzinfo is None:
            value["scheduled_at"]=None;value["scheduled_time"]=None;value["scheduled_time_kst"]=None
        else:
            value["source_timezone"]=value.get("source_timezone") or parsed.strftime("%z")
            value["scheduled_time_kst"]=parsed.astimezone(ZoneInfo("Asia/Seoul")).isoformat()
    else: value["scheduled_time_kst"]=None
    value["time_precision"]="EXACT_TIME" if value["scheduled_at"] else (value.get("time_precision") if value.get("time_precision") in {"DATE_ONLY","TIME_UNKNOWN","BMO","AMC","DURING_SESSION"} else "TIME_UNKNOWN")
    value["display_date"]=(value.get("scheduled_time_kst") or value.get("scheduled_date") or "")[:10]
    return value


def _events() -> list[dict]:
    if not SOURCE.is_file(): return []
    with SOURCE.open(encoding="utf-8-sig",newline="") as handle: rows=list(csv.DictReader(handle))
    events=[]
    for row in rows:
        if row.get("is_true_first_release")!="True" or not row.get("first_release_date"): continue
        series=row["series_id"]; date=datetime.fromisoformat(row["first_release_date"]).date()
        times={"08:30 ET":(8,30),"09:15 ET":(9,15)}
        exact=times.get(row.get("release_time_note"))
        utc=datetime.combine(date,time(*exact),ZoneInfo("America/New_York")).astimezone(timezone.utc) if exact else None
        events.append(normalize_event({"event_id":f"ALFRED-{series}-{row['date']}","event_type":"ECONOMIC","event_subtype":series,"title_ko":TITLE.get(series,series),"scheduled_time":utc.isoformat() if utc else None,"scheduled_date":date.isoformat(),
            "timezone":"America/New_York","status":"RELEASED","prior":None,"consensus":None,
            "actual":_number(row.get("first_release_value")),"revised":_number(row.get("latest_value")),"surprise":None,"affected_assets":ROUTING.get(series,["NQ"]),
            "importance":"HIGH" if series in {"CPIAUCSL","PCEPILFE","PAYEMS","GDPC1"} else "MEDIUM","source":"FRED/ALFRED release-vintage calendar",
            "source_role":"OFFICIAL_RELEASE_HISTORY","verification_status":"VERIFIED_HISTORICAL_RELEASE","transmission":"결정론적 자산 라우팅이며 방향 예측이 아닙니다.",
            "scenario_link_status":"FROZEN_CONTEXT_ONLY","forecast_recalculation_status":"FROZEN_MODEL_UNCHANGED","chart_marker_status":"AVAILABLE_HISTORICAL"}))
    return sorted(events,key=lambda row:row["display_date"])


def calendar_payload(start: str | None=None,end: str | None=None,event_type: str | None=None,asset: str | None=None) -> dict:
    from .future import schedule_state,merge_events,upcoming,nearest_high,taxonomy_coverage
    future,sources=schedule_state()
    rows=merge_events(_events(),future)
    all_rows=rows
    if start: rows=[row for row in rows if row["display_date"]>=start]
    if end: rows=[row for row in rows if row["display_date"]<=end]
    if event_type: rows=[row for row in rows if row["event_type"]==event_type]
    if asset: rows=[row for row in rows if asset.upper() in row["affected_assets"]]
    return {"events":rows,"categories":CATEGORIES,"source_count":int(SOURCE.is_file())+sum(s.get("last_successful_update") is not None for s in sources),"source_statuses":sources,"taxonomy_coverage":taxonomy_coverage(sources,all_rows),"upcoming_7_days":upcoming(all_rows,7),"upcoming_30_days":upcoming(all_rows,30),"next_verified_high_event":nearest_high(all_rows),"consensus_provider_status":"NOT_CONFIGURED_CONSENSUS_NULL","future_schedule_status":"AUTO_REFRESH_WITH_EXPLICIT_COVERAGE_STATUS","calendar_auto_refresh_seconds":3600,"ui_poll_seconds":60,"event_gate_hours":24,"event_gate_policy":"GOVERNANCE_EVENT_WINDOW_NOT_MODEL_OPTIMIZED"}


def event_payload(event_id: str) -> dict | None:
    return next((row for row in calendar_payload()["events"] if row["event_id"]==event_id),None)


def _number(value):
    try: return float(value)
    except (TypeError,ValueError): return None
