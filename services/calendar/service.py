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


def _events() -> list[dict]:
    with SOURCE.open(encoding="utf-8-sig",newline="") as handle: rows=list(csv.DictReader(handle))
    events=[]
    for row in rows:
        if row.get("is_true_first_release")!="True" or not row.get("first_release_date"): continue
        series=row["series_id"]; date=datetime.fromisoformat(row["first_release_date"]).date()
        hh,mm=(8,30) if row.get("release_time_note")=="08:30 ET" else (9,15)
        eastern=datetime.combine(date,time(hh,mm),ZoneInfo("America/New_York")); utc=eastern.astimezone(timezone.utc)
        events.append({"event_id":f"ALFRED-{series}-{row['date']}","event_type":"ECONOMIC","title_ko":TITLE.get(series,series),"scheduled_time":utc.isoformat(),
            "timezone":"America/New_York","scheduled_time_kst":utc.astimezone(ZoneInfo("Asia/Seoul")).isoformat(),"status":"RELEASED","prior":None,"consensus":None,
            "actual":_number(row.get("first_release_value")),"revised":_number(row.get("latest_value")),"surprise":None,"affected_assets":ROUTING.get(series,["NQ"]),
            "importance":"HIGH" if series in {"CPIAUCSL","PCEPILFE","PAYEMS","GDPC1"} else "MEDIUM","source":"FRED/ALFRED release-vintage calendar",
            "source_role":"OFFICIAL_RELEASE_HISTORY","verification_status":"VERIFIED_HISTORICAL_RELEASE","transmission":"결정론적 자산 라우팅이며 방향 예측이 아닙니다.",
            "scenario_link_status":"READY_FOR_PART6","forecast_recalculation_status":"NOT_CALIBRATED","chart_marker_status":"AVAILABLE_HISTORICAL"})
    return sorted(events,key=lambda row:row["scheduled_time"])


def calendar_payload(start: str | None=None,end: str | None=None,event_type: str | None=None,asset: str | None=None) -> dict:
    rows=_events()
    if start: rows=[row for row in rows if row["scheduled_time"][:10]>=start]
    if end: rows=[row for row in rows if row["scheduled_time"][:10]<=end]
    if event_type: rows=[row for row in rows if row["event_type"]==event_type]
    if asset: rows=[row for row in rows if asset.upper() in row["affected_assets"]]
    return {"events":rows,"source_count":1,"consensus_provider_status":"NOT_CONFIGURED_CONSENSUS_NULL","future_schedule_status":"NO_FABRICATED_FUTURE_EVENTS"}


def event_payload(event_id: str) -> dict | None:
    return next((row for row in _events() if row["event_id"]==event_id),None)


def _number(value):
    try: return float(value)
    except (TypeError,ValueError): return None
