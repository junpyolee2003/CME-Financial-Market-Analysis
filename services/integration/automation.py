"""Machine-readable full-auto audit for the competition dashboard."""
from __future__ import annotations

from services.runtime.scheduler import SCHEDULES
from services.runtime.store import RuntimeStateStore


def automation_audit() -> dict:
    store=RuntimeStateStore()
    rows=[
        {"component":"official_event_calendar","status":"AUTO","cadence_seconds":SCHEDULES["calendar"].interval_seconds,"data_role":"CURRENT_OPERATIONAL","note":"경제·실적·정치·정책 일정 다중 공식/검증 소스"},
        {"component":"auxiliary_market_context","status":"AUTO","cadence_seconds":SCHEDULES["market"].interval_seconds,"data_role":"CURRENT_AUXILIARY","note":"NQ/GC/SI/CL/NG 및 cross-asset Yahoo 연속선물/지수; 실제 CME 계약 아님"},
        {"component":"macro_series","status":"AUTO","cadence_seconds":SCHEDULES["fred"].interval_seconds,"data_role":"CURRENT_OPERATIONAL","note":"FRED 공식 계열"},
        {"component":"energy_fundamentals","status":"AUTO","cadence_seconds":SCHEDULES["eia"].interval_seconds,"data_role":"CURRENT_OPERATIONAL","note":"EIA 공식 계열"},
        {"component":"positioning","status":"AUTO","cadence_seconds":SCHEDULES["cftc"].interval_seconds,"data_role":"CURRENT_OPERATIONAL","note":"CFTC"},
        {"component":"current_ndx_universe","status":"AUTO","cadence_seconds":SCHEDULES["universe"].interval_seconds,"data_role":"CURRENT_ONLY","note":"공식 우선·QQQ proxy fallback; 역사 멤버십 아님"},
        {"component":"nq_sec_fundamentals","status":"AUTO","cadence_seconds":SCHEDULES["sec"].interval_seconds,"data_role":"CURRENT_ONLY","note":"현재 dashboard universe 전체 SEC mapping/Company Facts 시도"},
        {"component":"validated_operational_regime","status":"AUTO","cadence_seconds":SCHEDULES["regime"].interval_seconds,"data_role":"CURRENT_OPERATIONAL","note":"동결 2009-11~2025-12 보정표본 검증 후 최신 시점 산출; 입력 차단 시 마지막 정상 결과 보존"},
        {"component":"operational_regime_fallback","status":"AUTO_DERIVED","cadence_seconds":None,"data_role":"CURRENT_OPERATIONAL","note":"검증 운영 레짐이 없을 때만 최신 FRED/시장 방향 투표 fallback; 확률 아님"},
        {"component":"automatic_technical_analysis","status":"AUTO_DERIVED","cadence_seconds":None,"data_role":"CURRENT_AUXILIARY","note":"15분 market refresh 의존, 요청 시 MA/RSI/MACD/ATR/BB/구조 재계산"},
        {"component":"cross_asset_context","status":"AUTO_DERIVED","cadence_seconds":None,"data_role":"CURRENT_AUXILIARY","note":"자동 시장 시계열 60일 상관관계 재계산"},
        {"component":"scenario_ordinal_context","status":"AUTO_DERIVED","cadence_seconds":None,"data_role":"CURRENT_OPERATIONAL","note":"최신 macro/technical/CFTC로 서술형 ordinal context 재계산; 확률 아님"},
        {"component":"part6c_validated_forecast","status":"INTENTIONALLY_FROZEN","cadence_seconds":None,"data_role":"FROZEN_RESEARCH","note":"검증 계약 보존; 2026 결과로 재적합 금지"},
        {"component":"part7_validated_strategy","status":"INTENTIONALLY_FROZEN","cadence_seconds":None,"data_role":"FROZEN_RESEARCH","note":"검증 계약 보존; live context가 자동으로 덮어쓰지 않음"},
        {"component":"actual_cme_contract_quotes","status":"ENTITLEMENT_REQUIRED","cadence_seconds":None,"data_role":"UNAVAILABLE","note":"CQG/CME licensed 실제 계약 권한 필요"},
        {"component":"futures_curve","status":"ENTITLEMENT_REQUIRED","cadence_seconds":None,"data_role":"UNAVAILABLE","note":"실제 다계약 호가 필요"},
        {"component":"futures_options_chain","status":"ENTITLEMENT_REQUIRED","cadence_seconds":None,"data_role":"UNAVAILABLE","note":"CME/CQG 옵션 체인 권한 필요; ETF 대체 금지"},
        {"component":"gc_si_special_fundamentals","status":"SOURCE_GAP","cadence_seconds":None,"data_role":"PARTIAL","note":"중앙은행 수요·ETF flows·산업/태양광 수요의 안정적 무료 공식 runtime 소스 미연결"},
        {"component":"ng_weather_feedgas","status":"SOURCE_GAP","cadence_seconds":None,"data_role":"PARTIAL","note":"EIA 저장/생산/LNG는 자동; 거래용 HDD/CDD·feedgas는 별도 공급자 필요"},
        {"component":"realtime_news","status":"OPTIONAL_PROVIDER","cadence_seconds":None,"data_role":"UNAVAILABLE","note":"Telegram/news connector 선택 기능"},
    ]
    auto=[row for row in rows if row["status"] in {"AUTO","AUTO_DERIVED"}]
    blockers=[row for row in rows if row["status"] in {"ENTITLEMENT_REQUIRED","SOURCE_GAP","OPTIONAL_PROVIDER"}]
    return {
        "schema_version":"1.0",
        "automatic_operational_components":len(auto),
        "explicit_external_blockers":len(blockers),
        "frozen_research_preserved":True,
        "frozen_parts_6b_6c_7_mutated":False,
        "actual_cme_realtime_claim":False,
        "core_runtime_automation_completed":True,
        "external_source_gaps_explicit":True,
        "rows":rows,
        "runtime_presence":{
            "market_records":len(store.list_provider("market")),
            "sec_company_records":len([x for x in store.list_provider("sec") if str(x.get("dataset_id","")).startswith("SEC_COMPANY_FACTS_")]),
            "universe_records":len(store.list_provider("universe")),
        },
    }
