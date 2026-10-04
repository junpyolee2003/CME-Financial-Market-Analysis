"""Official NOAA/CPC weekly degree-day context for natural gas."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.request import Request, urlopen


BASE="https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/cdus/degree_days"
HDD_URL=f"{BASE}/wsahddy.txt"
CDD_URL=f"{BASE}/wsacddy.txt"


def fetch_text(url: str) -> str:
    with urlopen(Request(url,headers={"User-Agent":"CME-Research-Dashboard/1.0"}),timeout=30) as response:
        return response.read(2_000_000).decode("utf-8",errors="replace")


def parse_degree_day_summary(text: str, kind: str) -> dict:
    kind=kind.upper()
    date_match=re.search(r"LAST DATE OF DATA COLLECTION PERIOD IS\s+([A-Z]{3}\s+\d{1,2},\s+\d{4})",text,re.I)
    if not date_match:
        raise ValueError("NOAA_DEGREE_DAY_DATE_MISSING")
    observed=datetime.strptime(date_match.group(1).title(),"%b %d, %Y").date()
    segment=text
    weighting="POPULATION_WEIGHTED"
    if kind=="HDD":
        gas=text.find("GAS HOME HEATING CUSTOMER WEIGHTED")
        oil=text.find("OIL HOME HEATING CUSTOMER WEIGHTED")
        if gas<0 or oil<gas:
            raise ValueError("NOAA_GAS_WEIGHTED_HDD_SECTION_MISSING")
        segment=text[gas:oil]
        weighting="GAS_HOME_HEATING_CUSTOMER_WEIGHTED"
    rows=re.findall(r"^\s*UNITED STATES\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s*$",segment,re.M)
    if len(rows)!=1:
        raise ValueError("NOAA_NATIONAL_DEGREE_DAY_ROW_INVALID")
    values=[int(value) for value in rows[0]]
    return {"degree_day_type":kind,"weighting":weighting,"observation_period_end":observed.isoformat(),
        "weekly_total":values[0],"weekly_deviation_from_normal":values[1],"weekly_deviation_from_last_year":values[2],
        "cumulative_total":values[3],"cumulative_deviation_from_normal":values[4],"cumulative_deviation_from_last_year":values[5],
        "cumulative_deviation_from_normal_pct":None if values[6]==-999 else values[6],
        "cumulative_deviation_from_last_year_pct":None if values[7]==-999 else values[7]}


def noaa_degree_day_context() -> dict:
    hdd=parse_degree_day_summary(fetch_text(HDD_URL),"HDD")
    cdd=parse_degree_day_summary(fetch_text(CDD_URL),"CDD")
    if hdd["observation_period_end"]!=cdd["observation_period_end"]:
        raise ValueError("NOAA_HDD_CDD_PERIOD_MISMATCH")
    stamp=datetime.now(timezone.utc).isoformat()
    return {"schema_version":"1.0","dataset_id":"NOAA_WEEKLY_DEGREE_DAYS","provider":"NOAA Climate Prediction Center",
        "source_role":"OFFICIAL_NOAA_WEEKLY_DEGREE_DAY_CONTEXT","source_urls":{"hdd":HDD_URL,"cdd":CDD_URL},
        "latest_observation_date":hdd["observation_period_end"],"retrieved_at":stamp,"last_successful_update":stamp,
        "records":[hdd,cdd],"frequency":"weekly","realtime_claim":False,"feedgas_claim":False,
        "limitations":["NOAA 주간 관측 HDD/CDD 맥락이며 거래용 예보 또는 feedgas 자료가 아닙니다.",
            "HDD는 가스 난방고객 가중치, CDD는 인구 가중치이며 원문에 명시된 normal 기준을 그대로 사용합니다."]}
