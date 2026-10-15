"""Official-provider adapters with normalization and no implicit freshness claims."""
from __future__ import annotations

import json
import csv
import io
import os
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from math import isfinite

USER_AGENT="CME-Financial-Market-Analysis/5B-2 research terminal"


def _get_json(url: str, params: dict[str,Any], timeout: int=45) -> dict:
    query=urllib.parse.urlencode(params,doseq=True)
    request=urllib.request.Request(f"{url}?{query}",headers={"Accept":"application/json","User-Agent":USER_AGENT})
    with urllib.request.urlopen(request,timeout=timeout) as response:
        return json.load(response)


@dataclass(frozen=True)
class EIASeries:
    dataset_id: str
    asset: str
    path: str
    series: str
    frequency: str
    cadence_seconds: int
    label_ko: str
    unit: str


EIA_SERIES=(
    EIASeries("CL_COMMERCIAL_CRUDE_STOCKS","CL","petroleum/sum/sndw","WCESTUS1","weekly",86400,"미국 상업용 원유 재고","MBBL"),
    EIASeries("CL_CUSHING_STOCKS","CL","petroleum/sum/sndw","W_EPC0_SAX_YCUOK_MBBL","weekly",86400,"쿠싱 원유 재고","MBBL"),
    EIASeries("CL_GASOLINE_STOCKS","CL","petroleum/sum/sndw","WGTSTUS1","weekly",86400,"휘발유 재고","MBBL"),
    EIASeries("CL_DISTILLATE_STOCKS","CL","petroleum/sum/sndw","WDISTUS1","weekly",86400,"정제유 재고","MBBL"),
    EIASeries("CL_SPR_STOCKS","CL","petroleum/sum/sndw","WCSSTUS1","weekly",86400,"전략비축유","MBBL"),
    EIASeries("CL_US_PRODUCTION","CL","petroleum/sum/sndw","WCRFPUS2","weekly",86400,"미국 원유 생산","MBBL/D"),
    EIASeries("CL_REFINERY_UTILIZATION","CL","petroleum/sum/sndw","WPULEUS3","weekly",86400,"정제가동률","PERCENT"),
    EIASeries("NG_STORAGE","NG","natural-gas/stor/wkly","NW2_EPG0_SWO_R48_BCF","weekly",86400,"미국 천연가스 저장","BCF"),
    EIASeries("NG_PRODUCTION","NG","natural-gas/prod/sum","N9070US2","monthly",86400,"미국 천연가스 생산","MMCF"),
    EIASeries("NG_LNG_EXPORTS","NG","natural-gas/move/expc","N9133US2","monthly",86400,"미국 LNG 수출","MMCF"),
    EIASeries("NG_HENRY_HUB_FUTURES","NG","natural-gas/pri/fut","RNGWHHD","daily",21600,"Henry Hub 근월 선물 정산","USD/MMBTU"),
)


class FREDAdapter:
    provider_id="fred"
    def __init__(self,api_key: str | None=None): self.api_key=api_key or os.getenv("FRED_API_KEY")
    def fetch(self,series_id: str,limit: int=5000) -> dict:
        if not self.api_key: return self.fetch_public_current(series_id,limit)
        raw=_get_json("https://api.stlouisfed.org/fred/series/observations",{"series_id":series_id,"api_key":self.api_key,"file_type":"json","sort_order":"desc","limit":limit})
        return self.normalize(series_id,raw)
    def fetch_public_current(self,series_id: str,limit: int=5000) -> dict:
        # Official public graph exports provide current values only, no release
        # clock or historical vintage metadata. HTTP errors remain failures.
        url="https://fred.stlouisfed.org/graph/fredgraph.csv?"+urllib.parse.urlencode({"id":series_id})
        request=urllib.request.Request(url,headers={"User-Agent":USER_AGENT,"Accept":"text/csv"})
        with urllib.request.urlopen(request,timeout=20) as response:
            text=response.read(4_000_000).decode("utf-8-sig")
        reader=csv.DictReader(io.StringIO(text))
        if not reader.fieldnames or series_id not in reader.fieldnames:
            raise ValueError("FRED_PUBLIC_EXPORT_SCHEMA_INVALID")
        rows=[{"date":r.get("observation_date") or r.get("DATE"),"value":r.get(series_id)} for r in reader]
        result=self.normalize(series_id,{"observations":rows[-limit:]})
        result.update(source_endpoint=url,collection_mode="FRED_OFFICIAL_PUBLIC_CURRENT_EXPORT",
                      vintage_available=False, release_time_status="UNKNOWN_PUBLIC_CURRENT_EXPORT_NOT_RELEASE_CALENDAR")
        return result

    @staticmethod
    def normalize(series_id: str,raw: dict,retrieved_at: str | None=None) -> dict:
        retrieved_at=retrieved_at or datetime.now(timezone.utc).isoformat()
        observations=[]
        for row in raw.get("observations",[]):
            try: value=float(row["value"])
            except (KeyError,TypeError,ValueError): continue
            if not isfinite(value) or isinstance(row.get("value"), bool): continue
            try: datetime.fromisoformat(row["date"])
            except (ValueError,KeyError,TypeError): continue
            observations.append({"observation_date":row["date"],"value":value,"realtime_start":row.get("realtime_start"),"realtime_end":row.get("realtime_end")})
        observations.sort(key=lambda row:row["observation_date"])
        if not observations: raise ValueError(f"FRED_NO_VALID_OBSERVATIONS:{series_id}")
        return {"schema_version":"1.0","dataset_id":series_id,"provider":"FRED","source_role":"CURRENT_OPERATIONAL_OFFICIAL","retrieved_at":retrieved_at,
                "last_successful_update":retrieved_at,"latest_observation_date":observations[-1]["observation_date"],
                "released_at":None,"available_at":None,"release_time_status":"UNKNOWN_REALTIME_PERIOD_IS_QUERY_VINTAGE_NOT_PUBLICATION_TIME","observations":observations}


class EIAAdapter:
    provider_id="eia"
    def __init__(self,api_key: str | None=None): self.api_key=api_key or os.getenv("EIA_API_KEY")
    def fetch(self,spec: EIASeries,length: int=5000) -> dict:
        if not self.api_key: raise RuntimeError("EIA_API_KEY_NOT_CONFIGURED")
        raw=_get_json(f"https://api.eia.gov/v2/{spec.path}/data/",{"api_key":self.api_key,"frequency":spec.frequency,"data[0]":"value","facets[series][]":spec.series,
            "sort[0][column]":"period","sort[0][direction]":"desc","offset":"0","length":str(length)})
        return self.normalize(spec,raw)
    @staticmethod
    def normalize(spec: EIASeries,raw: dict,retrieved_at: str | None=None) -> dict:
        retrieved_at=retrieved_at or datetime.now(timezone.utc).isoformat(); observations=[]
        for row in raw.get("response",{}).get("data",[]):
            try: value=float(row["value"])
            except (KeyError,TypeError,ValueError): continue
            if not isfinite(value): continue
            observations.append({"observation_period":str(row["period"]),"value":value,"unit":row.get("unit") or spec.unit})
        observations.sort(key=lambda row:row["observation_period"])
        if not observations: raise ValueError(f"EIA_NO_VALID_OBSERVATIONS:{spec.dataset_id}")
        return {"schema_version":"1.0","dataset_id":spec.dataset_id,"provider":"EIA","asset":spec.asset,"series_id":spec.series,"label_ko":spec.label_ko,
                "source_role":"CURRENT_OPERATIONAL_OFFICIAL_RELEASE","frequency":spec.frequency,"retrieved_at":retrieved_at,"last_successful_update":retrieved_at,
                "latest_observation_period":observations[-1]["observation_period"],"release_time_status":"PROVIDER_RETRIEVAL_TIME_ONLY","observations":observations}


CFTC_CONTRACTS={"NQ":"209742","GC":"088691","SI":"084691","CL":"067651","NG":"023651"}


class CFTCAdapter:
    provider_id="cftc"
    endpoint="https://publicreporting.cftc.gov/resource/6dca-aqww.json"
    def fetch(self,asset: str,limit: int=260) -> dict:
        code=CFTC_CONTRACTS[asset]
        endpoint=("https://publicreporting.cftc.gov/resource/gpe5-46if.json" if asset=="NQ"
                  else "https://publicreporting.cftc.gov/resource/72hh-3qpy.json")
        raw=_get_json(endpoint,{"$where":f"cftc_contract_market_code='{code}'","$order":"report_date_as_yyyy_mm_dd DESC","$limit":str(limit)})
        result=self.normalize(asset,raw)
        result["source_endpoint"]=endpoint
        return result
    @staticmethod
    def normalize(asset: str,rows: list[dict],retrieved_at: str | None=None) -> dict:
        retrieved_at=retrieved_at or datetime.now(timezone.utc).isoformat(); normalized=[]
        for row in rows:
            def number(*keys):
                for key in keys:
                    try:
                        value=float(row[key])
                        if isfinite(value): return value
                    except (KeyError,TypeError,ValueError): pass
                return None
            if asset=="NQ" and "lev_money_positions_long" in row:
                category="TFF_LEVERAGED_FUNDS";prefix="lev_money_positions_"
                long=number(prefix+"long");short=number(prefix+"short");spread=number(prefix+"spread")
            elif "m_money_positions_long_all" in row:
                category="MANAGED_MONEY";prefix="m_money_positions_"
                long=number(prefix+"long_all");short=number(prefix+"short_all");spread=number(prefix+"spread_all")
            else:
                category="LEGACY_OR_TFF_SECONDARY_CONTEXT_ONLY" if asset=="NQ" else "LEGACY_NONCOMMERCIAL"
                long=number("noncomm_positions_long_all");short=number("noncomm_positions_short_all");spread=number("noncomm_postions_spread_all")
            oi=number("open_interest_all")
            normalized.append({"report_date":str(row.get("report_date_as_yyyy_mm_dd") or row.get("report_date"))[:10],"release_date":None,
                "contract_code":CFTC_CONTRACTS[asset],"category":category,
                "long":long,"short":short,"spread":spread,"open_interest":oi,
                "net":long-short if long is not None and short is not None else None,"net_pct_oi":(long-short)/oi if long is not None and short is not None and oi else None})
        normalized=[row for row in normalized if row["report_date"] not in {"None",""}]
        normalized.sort(key=lambda row:row["report_date"])
        if not normalized: raise ValueError(f"CFTC_NO_VALID_ROWS:{asset}")
        return {"schema_version":"1.0","dataset_id":f"{asset}_CFTC_POSITIONING","asset":asset,"provider":"CFTC","source_role":"CURRENT_OPERATIONAL_OFFICIAL_RELEASE",
                "retrieved_at":retrieved_at,"last_successful_update":retrieved_at,"definition":normalized[-1]["category"],"latest_observation_date":normalized[-1]["report_date"],
                "release_time_status":"UNKNOWN_NOT_REPORT_DATE","pit_eligible":False,"records":normalized}

