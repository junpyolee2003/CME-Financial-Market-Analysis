"""Canonical multi-asset state with strict current/historical separation."""
from __future__ import annotations

from datetime import datetime,timedelta,timezone
import json

import yaml

from services.calendar.service import calendar_payload
from services.integration.technical import technical_state
from services.integration.frozen import forecast, strategy as strategy_contract, evidence
from services.integration.live_analysis import operational_regime_overlay, cross_asset_context, scenario_context, nq_fundamental_runtime_summary
from services.runtime.market import market_record
from services.runtime.providers import EIA_SERIES
from services.runtime.store import RuntimeStateStore
from .contracts import AssetState,ComponentState,ErrorCode,FreshnessStatus,SafeError
from .freshness import label_ko
from .macro import regime_payload
from .providers import option_status,provider_registry
from .registry import ASSETS,ROOT

DRIVERS=yaml.safe_load((ROOT/"config/asset_driver_registry_v1.yaml").read_text(encoding="utf-8"))["assets"]
PROVENANCE={
    "NQ":{"source_branch":"NASDAQ100","source_commit":"67b4ac7568fc71e956860176debfa8e85cb5b4cd","source_file":"analysis/nq/results/part1-4","reuse_decision":"REUSE","port_status":"READ_ONLY_ADAPTER"},
    "GC":{"source_branch":"gold","source_commit":"63db5c540d0aab64505fc61ce447ce2143c4380a","source_file":"analysis/results/gold","reuse_decision":"REUSE","port_status":"COMPACT_EVIDENCE_ADAPTER"},
    "SI":{"source_branch":"silver","source_commit":"34a58b5efb1bd3e9c3713bb181c3707f77ebc9ee","source_file":"analysis/results/silver_research","reuse_decision":"EXTEND","port_status":"COMPACT_EVIDENCE_ADAPTER_TRADE_PLAN_EXCLUDED"},
    "CL":{"source_branch":"analysis/wti-first-pass","source_commit":"1ca3bd6fd7816d7e5be9d5925de49dab05c3f118","source_file":"analysis/results/wti_first_pass","reuse_decision":"EXTEND","port_status":"COMPACT_EVIDENCE_ADAPTER"},
    "NG":{"source_branch":"NG-Analysis","source_commit":"2f33019cd1725a5985430fe6c276d120dcdc78c2","source_file":"analysis/results/ng/part1;analysis/results/ng/part2;analysis/results/ng/part3","reuse_decision":"REUSE_EXTEND","port_status":"COMPACT_EVIDENCE_ADAPTER_OPTIONS_AND_TRADE_REJECTED"},
}


def _component(asset,component,status,historical,provider,role,payload=None,*,freshness=FreshnessStatus.UNAVAILABLE,auto=False,automatic="NOT_IMPLEMENTED",limitations=None,error=None,as_of=None,research="DESCRIPTIVE",validation="VALIDATION_PENDING"):
    now=datetime.now(timezone.utc)
    return ComponentState(component_id=component,asset=asset,status=status,historical_or_current=historical,as_of=as_of,event_time=as_of,received_at=None,computed_at=now,
        provider=provider,source_role=role,freshness_status=freshness,freshness_label_ko=label_ko(freshness),auto_update_capable=auto,automatic_update_status=automatic,
        research_status=research,validation_status=validation,pit_status="CURRENT_ONLY" if historical=="CURRENT_OPERATIONAL_STATE" else "READ_ONLY_EVIDENCE",
        lookahead_status="NO_FUTURE_DATA_PROMOTED",data_quality_status="AVAILABLE" if payload else "NO_DATA",payload=payload,limitations=limitations or [],error_state=error)


def _runtime_component(asset: str,component: str,provider: str,dataset_ids: list[str]) -> ComponentState:
    store=RuntimeStateStore(); records=[store.read(provider,dataset_id) for dataset_id in dataset_ids]; records=[record for record in records if record]
    if not records:
        return _component(asset,component,"CONFIGURED_NOT_PROBED_OR_NO_SUCCESS","UNAVAILABLE",provider.upper(),"CURRENT_OPERATIONAL_OFFICIAL",None,
            auto=True,automatic="IMPLEMENTED_NO_SUCCESSFUL_COLLECTION_YET",limitations=["성공한 수집 시각 전에는 신선도를 주장하지 않습니다."],
            error=SafeError(code=ErrorCode.NO_DATA,message_ko="운영 저장소에 성공한 공급자 수집이 없습니다."))
    now=datetime.now(timezone.utc)
    source_dates=[];stale=False
    for record in records:
        raw=record.get("latest_observation_date") or record.get("latest_observation_period")
        if not raw and record.get("records"): raw=record["records"][-1].get("report_date")
        source_time=None
        if raw:
            try: source_time=datetime.fromisoformat(raw+"-01" if len(raw)==7 else raw).replace(tzinfo=timezone.utc)
            except ValueError: pass
        received=datetime.fromisoformat(record["last_successful_update"].replace("Z","+00:00"))
        age=(now-source_time).total_seconds() if source_time else None
        cadence=65 if record.get("frequency")=="monthly" else 14 if provider in {"cftc","eia"} else 65
        is_stale=age is None or age>cadence*86400 or (now-received).total_seconds()>8*86400
        stale=stale or is_stale
        if source_time: source_dates.append(source_time)
        record["provenance"]={"source":provider.upper(),"source_role":record.get("source_role"),"source_timestamp":raw,
            "source_time_precision":"OBSERVATION_DATE_OR_PERIOD_NOT_RELEASE_TIME","received_at":received.isoformat(),
            "age_seconds":age,"freshness_status":"STALE" if is_stale else "CURRENT_SCHEDULED","realtime_claim":False}
    as_of=min(source_dates) if source_dates else None
    result=_component(asset,component,"READY_CURRENT","CURRENT_OPERATIONAL_STATE",provider.upper(),"CURRENT_OPERATIONAL_OFFICIAL",{"datasets":records},
        freshness=FreshnessStatus.STALE if stale else FreshnessStatus.CURRENT_SCHEDULED,auto=True,automatic="IMPLEMENTED",as_of=as_of,validation="NORMALIZED_ATOMIC_RUNTIME_STORE")
    result.received_at=max(datetime.fromisoformat(r["last_successful_update"].replace("Z","+00:00")) for r in records)
    return result



def _relationship_summary(asset):
    return {
        "NQ":[{"family":"macro/fundamental/driver/cross-asset/technical","q_status":"GLOBAL_FDR_SIGNIFICANT_0","stability":"MIXED","roll_sensitivity":"REPORTED_IN_FROZEN_RESULTS"}],
        "GC":[{"family":"regime/real-yield/DXY","q_status":"TEAM_RESEARCH_NOT_PRODUCTION_MODEL","stability":"SOURCE_REPORTED"}],
        "SI":[{"family":"macro/CFTC/seasonality/technical/curve","q_status":"UNVALIDATED_RESEARCH","stability":"SOURCE_REPORTED"}],
        "CL":[{"family":"EIA/CFTC/curve/regime/roll","q_status":"FIRST_PASS_DESCRIPTIVE","stability":"SOURCE_REPORTED"}],
        "NG":[{"family":"macro/fundamental/weather/curve/seasonality/CFTC","q_status":"UNVALIDATED_RESEARCH","stability":"SOURCE_REPORTED"}],
    }[asset]


def _historical(asset: str) -> ComponentState:
    evidence={"provenance":PROVENANCE[asset],"model_or_research_version":f"{asset.lower()}_team_research_read_only","sample":"See source artifact; no recomputation in dashboard",
        "global_fdr_status":"0 significant primary families" if asset=="NQ" else "NOT_UNIFORMLY_VALIDATED","relationships":_relationship_summary(asset),
        "limitations":["역사적 연구 근거이며 현재 운용 상태가 아닙니다.","원본 팀 브랜치의 표본·PIT·롤 한계를 유지합니다."]}
    return _component(asset,"historical_evidence","READY_HISTORICAL","HISTORICAL_RESEARCH_EVIDENCE","REPOSITORY","TEAM_BRANCH_FROZEN_RESEARCH",evidence,
        freshness=FreshnessStatus.AUXILIARY,research="READ_ONLY_HISTORICAL_EVIDENCE",validation="SOURCE_LIMITATIONS_PRESERVED")


def asset_state(asset_id: str) -> AssetState | None:
    asset=next((item for item in ASSETS if item.asset_id==asset_id.upper()),None)
    if not asset: return None
    aid=asset.asset_id; now=datetime.now(timezone.utc); frozen_regime=regime_payload(); live_regime=operational_regime_overlay()
    store=RuntimeStateStore()
    fast_overlay=store.read("fast_market",f"{aid}_FAST_MARKET_OVERLAY") or {}
    market=market_record(store,aid)
    if market:
        current=_component(
            aid,"current_state","READY_AUXILIARY_CURRENT","CURRENT_OPERATIONAL_STATE","Yahoo Finance",
            "AUXILIARY_CONTINUOUS_MARKET_CONTEXT",
            {"price":market.get("price"),"change":market.get("change"),"change_pct":market.get("change_pct"),
             "source_timestamp":market.get("source_timestamp"),"received_at":market.get("retrieved_at"),
             "actual_contract":False,"realtime_claim":False,"symbol":market.get("symbol")},
            freshness=FreshnessStatus.AUXILIARY,auto=True,automatic="IMPLEMENTED_15_MINUTE_MARKET_REFRESH",
            limitations=market.get("limitations") or ["실제 선택 CME 계약 시세가 아닌 자동 보조 연속선물 컨텍스트입니다."],
            validation="AUTOMATIC_AUXILIARY_MARKET_CONTEXT",
        )
    else:
        current=_component(aid,"current_state","PROVIDER_REQUIRED","UNAVAILABLE","PROVIDER_NEUTRAL","ACTUAL_CURRENT_CONTRACT",None,
            automatic="AUXILIARY_AUTO_REFRESH_AWAITING_FIRST_SUCCESS",limitations=["실제 현재 계약 시세 공급자와 권한이 필요합니다."],
            error=SafeError(code=ErrorCode.ENTITLEMENT_REQUIRED,message_ko="실제 계약 시세 공급자 미연결"))

    fred_ids=[item for item in DRIVERS[aid]["macro"] if item not in {"DXY","VIX","VXN","MOVE","CREDIT","HY_OAS","ISM_MFG"}]
    macro_component=_runtime_component(aid,"macro","fred",fred_ids)
    live_macro_payload={
        "frozen_regime_reference":{"final_regime":frozen_regime["final_regime"],"effective_date":frozen_regime["effective_date"]},
        "operational_regime_overlay":live_regime,
        "fast_market_risk_context":fast_overlay or {"status":"AWAITING_FAST_MARKET_REFRESH","actual_contract":False,"cme_realtime_claim":False},
        "datasets":(macro_component.payload or {}).get("datasets",[]) if isinstance(macro_component.payload,dict) else [],
    }
    macro_component.payload=live_macro_payload
    macro_component.auto_update_capable=True
    macro_component.automatic_update_status="IMPLEMENTED_FRED_6H_PLUS_ON_REQUEST_OPERATIONAL_OVERLAY"

    eia_ids=[spec.dataset_id for spec in EIA_SERIES if spec.asset==aid]
    fundamentals=_runtime_component(aid,"fundamentals","eia",eia_ids) if eia_ids else _component(
        aid,"fundamentals","PROVIDER_GAP","UNAVAILABLE","UNCONFIGURED","ASSET_SPECIFIC_FUNDAMENTALS",
        {"driver_requirements":DRIVERS[aid]["fundamentals"]},automatic="NO_RELIABLE_FREE_AUTOMATIC_SOURCE",
        limitations=["검증 가능한 자동 공식 공급원이 연결된 항목만 현재값을 제공합니다."])

    if aid=="NG":
        weather=store.read("noaa","NOAA_WEEKLY_DEGREE_DAYS")
        payload=fundamentals.payload if isinstance(fundamentals.payload,dict) else {"datasets":[]}
        payload.setdefault("datasets",[])
        if weather: payload["datasets"].append(weather)
        payload["weather_status"]="OFFICIAL_NOAA_WEEKLY_CONTEXT" if weather else "AWAITING_NOAA_AUTOMATIC_REFRESH"
        payload["feedgas_status"]="SOURCE_GAP"
        fundamentals.payload=payload

    if aid=="NQ":
        sec_rows=[]
        for record in store.list_provider("sec"):
            if not str(record.get("dataset_id","")).startswith("SEC_COMPANY_FACTS_"):
                continue
            for metric in record.get("metrics") or []:
                sec_rows.append({
                    "ticker":record.get("ticker"),"company_name":record.get("company_name"),
                    "metric":metric.get("metric"),"concept":metric.get("concept"),"value":metric.get("value"),
                    "unit":metric.get("unit"),"period_end":metric.get("period_end"),
                    "available_at":metric.get("filing_date"),"received_at":record.get("retrieved_at"),
                    "source_role":"CURRENT_PROXY_UNIVERSE_NOT_HISTORICAL_MEMBERSHIP","realtime_claim":False,
                })
        sec_summary=nq_fundamental_runtime_summary()
        fundamentals=_component(
            aid,"fundamentals","READY_CURRENT_PROXY" if sec_rows else "AWAITING_SEC_CURRENT_UNIVERSE_REFRESH","CURRENT_OPERATIONAL_STATE","SEC",
            "CURRENT_PROXY_UNIVERSE_NOT_HISTORICAL_MEMBERSHIP",
            {"records":sec_rows,"summary":sec_summary},freshness=FreshnessStatus.CURRENT_SCHEDULED if sec_rows else FreshnessStatus.UNAVAILABLE,
            auto=True,automatic="IMPLEMENTED_DAILY_FULL_CURRENT_UNIVERSE",
            limitations=["현재 대시보드 유니버스용 공시 맥락이며 역사 NDX 구성·역사 지수 집계로 사용하지 않습니다."],
            validation="OFFICIAL_FILING_CONTEXT_CURRENT_ONLY",
        )

    technical_payload=technical_state(aid)
    technical_payload["fast_market_overlay"]=fast_overlay or {
        "status":"AWAITING_FAST_MARKET_REFRESH",
        "actual_contract":False,
        "cme_realtime_claim":False,
    }
    technical_payload["analysis_data_stack"]={
        "long_horizon":{
            "provider":"Yahoo Finance",
            "dataset_id":f"{aid}_AUTO_AUX",
            "history_mode":"PROVIDER_MAX_AVAILABLE",
            "source_role":"AUXILIARY_CONTINUOUS_MARKET_CONTEXT",
            "actual_contract":False,
        },
        "intraday":{
            "provider":"Binance Futures TradFi",
            "dataset_id":f"{aid}_FAST_MARKET_OVERLAY",
            "history_mode":"PROVIDER_MAX_AVAILABLE_FOR_CHART_RECENT_WINDOW_FOR_60S_ANALYSIS",
            "source_role":"REALTIME_TRADFI_PROXY_NOT_CME",
            "actual_contract":False,
        },
        "integration_rule":"SAME_ASSET_DECISION_CONTEXT_SEPARATE_PRICE_AXES_NO_SYNTHETIC_STITCH",
    }
    technical_current=technical_payload.get("historical_or_current")=="CURRENT_OPERATIONAL_STATE"
    technical=_component(
        aid,"technical","READY_AUTOMATIC_AUXILIARY" if technical_current else "AUTOMATIC_MARKET_CONTEXT_UNAVAILABLE",
        "CURRENT_OPERATIONAL_STATE" if technical_current else "UNAVAILABLE",
        technical_payload.get("provider","Yahoo auxiliary"),technical_payload.get("source_role","CONTINUOUS_RESEARCH_SERIES"),
        technical_payload,freshness=FreshnessStatus.AUXILIARY if technical_current else FreshnessStatus.UNAVAILABLE,auto=technical_current,
        automatic=technical_payload.get("automatic_update_status","TRACKED_FALLBACK_ONLY"),
        research="AUTOMATIC_DESCRIPTIVE_TECHNICAL_CONTEXT" if technical_current else "FROZEN_RESEARCH_VIEW_SEPARATE",
        validation="COMMON_ENGINE_DETERMINISTIC",
    )

    curve=_component(aid,"curve","PROVIDER_REQUIRED","UNAVAILABLE","PROVIDER_NEUTRAL","ACTUAL_MULTI_CONTRACT_QUOTES",None,
        automatic="ENTITLED_MULTI_CONTRACT_PROVIDER_REQUIRED",limitations=["연속선물은 선물곡선으로 사용하지 않습니다."],
        error=SafeError(code=ErrorCode.NO_DATA,message_ko="실제 다계약 호가가 없습니다."))
    positioning=_runtime_component(aid,"positioning","cftc",[f"{aid}_CFTC_POSITIONING"])
    option=option_status(aid); options=_component(
        aid,"options","ENTITLEMENT_REQUIRED","UNAVAILABLE","CQG_OR_CME_LICENSED","FUTURES_OPTIONS_ONLY",option,
        freshness=FreshnessStatus.ENTITLEMENT_REQUIRED,automatic="ENTITLEMENT_REQUIRED_NOT_IMPLEMENTED",
        limitations=["ETF 옵션 대체 금지","체인 부재 시 Wall/Max Pain/Gamma를 계산하지 않습니다."],
        error=SafeError(code=ErrorCode.ENTITLEMENT_REQUIRED,message_ko="선물 옵션 권한이 필요합니다."))

    cross_payload=cross_asset_context(aid)
    cross_ready=bool(cross_payload.get("metrics"))
    cross=_component(
        aid,"cross_asset","READY_AUTOMATIC_AUXILIARY" if cross_ready else "READY_HISTORICAL_CURRENT_PENDING",
        "CURRENT_OPERATIONAL_STATE" if cross_ready else "HISTORICAL_RESEARCH_EVIDENCE",
        "Yahoo automatic auxiliary" if cross_ready else "REPOSITORY","AUXILIARY_CONTINUOUS_MARKET_CONTEXT" if cross_ready else "COMMON_CROSS_ASSET_INTERFACE",
        {**cross_payload,"historical_relationships":_relationship_summary(aid)},
        freshness=FreshnessStatus.AUXILIARY,auto=cross_ready,
        automatic="IMPLEMENTED_15_MINUTE_MARKET_DEPENDENCY" if cross_ready else "AWAITING_AUTOMATIC_MARKET_REFRESH",
        limitations=["현재 상관관계는 보조 연속시계열의 서술 통계이며 인과관계를 주장하지 않습니다."])

    events_rows=calendar_payload(asset=aid)["events"][-50:]
    events=_component(
        aid,"events","READY_AUTOMATIC_VERIFIED","CURRENT_OPERATIONAL_STATE","MULTI_OFFICIAL",
        "VERIFIED_EVENT_CALENDAR",{"events":events_rows,"routing_types":DRIVERS[aid]["events"]},
        freshness=FreshnessStatus.CURRENT_SCHEDULED,auto=True,automatic="IMPLEMENTED_HOURLY_MULTI_SOURCE_CALENDAR")

    historical=_historical(aid)
    frozen_forecast=forecast(aid); frozen_strategy=strategy_contract(aid)
    live_scenario=scenario_context(aid,technical_payload,frozen_strategy)
    scenario=_component(
        aid,"scenario_inputs","READY_AUTOMATIC_ORDINAL_CONTEXT","CURRENT_OPERATIONAL_STATE","RUNTIME",
        "AUTOMATIC_OPERATIONAL_CONTEXT",{"operational":live_scenario,"frozen_reference_states":frozen_forecast["monthly_states"]},
        freshness=FreshnessStatus.AUXILIARY,auto=True,automatic="COMPUTED_ON_REQUEST_WITH_60S_FAST_MARKET_OVERLAY",
        validation="ORDINAL_ONLY_NO_UNVALIDATED_PROBABILITIES",
        limitations=["운영 컨텍스트는 동결 Part 6C 확률이나 Part 7 전략을 덮어쓰지 않습니다."])

    monthly=_component(aid,"monthly_outlook","FROZEN_CALIBRATED_FORECAST","HISTORICAL_RESEARCH_EVIDENCE","REPOSITORY",
        "PART6C_FROZEN_CONTRACT",frozen_forecast,freshness=FreshnessStatus.STALE,automatic="INTENTIONALLY_FROZEN_NO_REFIT",validation="FROZEN_PART6C",
        limitations=["자동 데이터 갱신과 별개로 검증된 Part 6C 연구 계약은 재학습하지 않습니다."])
    strategy=_component(aid,"strategy","FROZEN_STRATEGY_EXECUTION_BLOCKED","HISTORICAL_RESEARCH_EVIDENCE","REPOSITORY",
        "PART7_FROZEN_CONTRACT",frozen_strategy,freshness=FreshnessStatus.STALE,automatic="INTENTIONALLY_FROZEN_NO_REFIT",
        validation="FROZEN_PART7",limitations=["실시간 운영 컨텍스트가 자동 갱신되어도 검증된 Part 7 전략은 자동 재적합하지 않습니다."])

    historical.payload=evidence(aid)
    drivers=_component(aid,"market_drivers","READY_REGISTRY","HISTORICAL_RESEARCH_EVIDENCE","CONFIG","ASSET_DRIVER_REGISTRY",DRIVERS[aid],
        freshness=FreshnessStatus.AUXILIARY,automatic="VERSIONED_CONFIG")
    blocks=[current,macro_component,fundamentals,drivers,technical,curve,positioning,options,cross,events,historical,scenario,monthly,strategy]
    return AssetState(
        asset_id=aid,standard_symbol=asset.standard_symbol,micro_symbol=asset.micro_symbol,as_of=now,computed_at=now,
        current_contract={"status":"PROVIDER_REQUIRED","symbol":None,"expiry":None,"roll_window":None,"actual_contract":True,
                          "auxiliary_current_context_available":bool(market)},
        current_state=current,macro=macro_component,fundamentals=fundamentals,market_drivers=drivers,technical=technical,curve=curve,
        positioning=positioning,options=options,cross_asset=cross,events=events,historical_evidence=historical,
        scenario_inputs=scenario,monthly_outlook=monthly,strategy=strategy,provider_health=provider_registry(),
        component_status={item.component_id:item.status for item in blocks},
        overall_data_status="AUTOMATIC_OPERATIONAL_WITH_EXPLICIT_ENTITLEMENT_AND_RESEARCH_GAPS",
    )


def asset_payload(asset_id: str) -> dict | None:
    state=asset_state(asset_id)
    if not state: return None
    payload=state.model_dump(mode="json")
    payload["current_state_component"]=payload["current_state"]
    current_payload=(payload["current_state"].get("payload") or {})
    payload["current_state"]={
        "status":payload["current_state"]["status"],
        "price":current_payload.get("price"),"change":current_payload.get("change"),"change_pct":current_payload.get("change_pct"),
        "event_time":current_payload.get("source_timestamp"),
        "message_ko":"자동 보조 연속선물 컨텍스트 · 실제 선택 CME 계약 시세 아님" if current_payload else "현재 실제 계약 시세 공급자 미연결",
        "historical_or_current":payload["current_state"]["historical_or_current"],
        "freshness_status":payload["current_state"]["freshness_status"],
        "actual_contract":False,
    }
    payload["options_component"]=payload["options"]
    payload["options"]=option_status(state.asset_id)
    payload["identity"]=next(item.model_dump() for item in ASSETS if item.asset_id==state.asset_id)
    payload["historical_research"]={"status":"AVAILABLE_READ_ONLY","source_role":"CONTINUOUS_RESEARCH_SERIES","live_current_claim":False,"warning_ko":"보조 연속선물 연구 자료이며 실제 현재 계약 시세가 아닙니다."}
    if state.asset_id=="NQ":
        frozen=json.loads((ROOT/"analysis/nq/results/part4/pass2/technical_current_operational_status.json").read_text(encoding="utf-8"))
        payload["historical_research"].update({"snapshot_as_of":frozen["historical_research_snapshot_as_of"],"freshness_status":frozen["freshness_status"],"operational_status":frozen["operational_status"]})
    payload["sections"]={"overview":"INTEGRATED","fundamentals":state.fundamentals.status,"technical":state.technical.status,"curve_positioning":f"{state.curve.status}/{state.positioning.status}","cross_asset":state.cross_asset.status,"historical_evidence":state.historical_evidence.status,"scenario":state.scenario_inputs.status,"monthly_outlook":state.monthly_outlook.status,"strategy":state.strategy.status}
    return payload
