"""Provider boundaries and module-scoped degradation states."""
from __future__ import annotations

import os
from datetime import datetime,timedelta,timezone
from typing import Protocol

from services.runtime.store import RuntimeStateStore
from .contracts import ErrorCode, FreshnessStatus, ProviderHealth


class ProviderAdapter(Protocol):
    provider_id: str
    def status(self) -> ProviderHealth: ...


def _configured(*names: str) -> bool:
    return all(bool(os.getenv(name, "").strip()) for name in names)


def _observation(records: list[dict],max_age_days: int) -> tuple[datetime | None,FreshnessStatus]:
    timestamps=[]
    for record in records:
        try: timestamps.append(datetime.fromisoformat(record["last_successful_update"].replace("Z","+00:00")))
        except (AttributeError,KeyError,TypeError,ValueError): pass
    if not timestamps: return None,FreshnessStatus.UNAVAILABLE
    latest=max(timestamps); latest=latest if latest.tzinfo else latest.replace(tzinfo=timezone.utc)
    return latest,FreshnessStatus.CURRENT_SCHEDULED if datetime.now(timezone.utc)-latest<=timedelta(days=max_age_days) else FreshnessStatus.STALE


def provider_registry() -> list[ProviderHealth]:
    fred = _configured("FRED_API_KEY")
    eia = _configured("EIA_API_KEY")
    telegram = _configured("TELEGRAM_API_ID", "TELEGRAM_API_HASH")
    store=RuntimeStateStore()
    fred_success=store.list_provider("fred")
    eia_success=store.list_provider("eia")
    cftc_success=store.list_provider("cftc")
    sec_configured=_configured("SEC_USER_AGENT")
    sec_success=store.list_provider("sec")
    market_success=store.list_provider("market")
    universe_success=store.list_provider("universe")
    regime_success=store.list_provider("regime")
    calendar_success=store.list_provider("calendar")
    noaa_success=store.list_provider("noaa")
    fred_last,fred_freshness=_observation(fred_success,2);eia_last,eia_freshness=_observation(eia_success,2)
    cftc_last,cftc_freshness=_observation(cftc_success,8);sec_last,sec_freshness=_observation(sec_success,2)
    market_last,market_freshness=_observation(market_success,1);universe_last,universe_freshness=_observation(universe_success,2)
    regime_last,regime_freshness=_observation(regime_success,2)
    calendar_last,calendar_freshness=_observation(calendar_success,2);noaa_last,noaa_freshness=_observation(noaa_success,9)
    providers = [
        ProviderHealth(provider_id="fred", provider_name="FRED / ALFRED", category="MACRO", configured=fred, authenticated=None, entitled=True,
            connection_status=("SUCCESS" if fred_freshness==FreshnessStatus.CURRENT_SCHEDULED else "SUCCESS_STALE") if fred_success else ("CONFIGURED_NOT_PROBED" if fred else "NOT_CONFIGURED"), last_success=fred_last,freshness_status=fred_freshness,
            error_code=None if fred_success else (ErrorCode.DEGRADED if fred else ErrorCode.PROVIDER_NOT_CONFIGURED), error_message_safe=None if fred_success else ("FRED 수집 성공 기록이 없습니다." if fred else "FRED 키가 설정되지 않았습니다."), degraded_mode=not bool(fred_success), affected_components=["macro_current_refresh"]),
        ProviderHealth(provider_id="eia", provider_name="U.S. EIA", category="ENERGY", configured=eia, authenticated=None, entitled=True,
            connection_status=("SUCCESS" if eia_freshness==FreshnessStatus.CURRENT_SCHEDULED else "SUCCESS_STALE") if eia_success else ("CONFIGURED_NOT_PROBED" if eia else "NOT_CONFIGURED"), last_success=eia_last,freshness_status=eia_freshness,
            error_code=None if eia_success else (ErrorCode.DEGRADED if eia else ErrorCode.PROVIDER_NOT_CONFIGURED), error_message_safe=None if eia_success else ("EIA 수집 성공 기록이 없습니다." if eia else "EIA 키가 설정되지 않았습니다."), degraded_mode=not bool(eia_success), affected_components=["energy_fundamentals"]),
        ProviderHealth(provider_id="cftc",provider_name="CFTC Public Reporting",category="POSITIONING",configured=True,authenticated=None,entitled=True,
            connection_status=("SUCCESS" if cftc_freshness==FreshnessStatus.CURRENT_SCHEDULED else "SUCCESS_STALE") if cftc_success else "IMPLEMENTED_NOT_PROBED",last_success=cftc_last,freshness_status=cftc_freshness,
            error_code=None if cftc_success else ErrorCode.DEGRADED,error_message_safe=None if cftc_success else "CFTC 수집 성공 기록이 없습니다.",degraded_mode=not bool(cftc_success),affected_components=["positioning"]),
        ProviderHealth(provider_id="sec",provider_name="SEC Company Facts",category="FUNDAMENTALS",configured=sec_configured,authenticated=None,entitled=True,
            connection_status=("SUCCESS" if sec_freshness==FreshnessStatus.CURRENT_SCHEDULED else "SUCCESS_STALE") if sec_success else ("CONFIGURED_NOT_PROBED" if sec_configured else "NOT_CONFIGURED"),last_success=sec_last,freshness_status=sec_freshness,
            error_code=None if sec_success else (ErrorCode.DEGRADED if sec_configured else ErrorCode.PROVIDER_NOT_CONFIGURED),error_message_safe=None if sec_success else "SEC_USER_AGENT 설정 및 성공 수집이 필요합니다.",degraded_mode=not bool(sec_success),affected_components=["nq_current_fundamentals"]),
        ProviderHealth(provider_id="market",provider_name="Yahoo automatic auxiliary market",category="MARKET_CONTEXT",configured=True,authenticated=None,entitled=None,
            connection_status=("SUCCESS" if market_freshness==FreshnessStatus.CURRENT_SCHEDULED else "SUCCESS_STALE") if market_success else "IMPLEMENTED_NOT_PROBED",
            last_success=market_last,freshness_status=FreshnessStatus.AUXILIARY if market_success else FreshnessStatus.UNAVAILABLE,
            error_code=None if market_success else ErrorCode.DEGRADED,error_message_safe=None if market_success else "자동 보조 시장 컨텍스트 첫 수집 대기",
            degraded_mode=not bool(market_success),affected_components=["auxiliary_current_prices","automatic_technical","cross_asset_context"]),
        ProviderHealth(provider_id="universe",provider_name="Nasdaq/QQQ current universe",category="UNIVERSE",configured=True,authenticated=None,entitled=None,
            connection_status=("SUCCESS" if universe_freshness==FreshnessStatus.CURRENT_SCHEDULED else "SUCCESS_STALE") if universe_success else "TRACKED_FALLBACK",
            last_success=universe_last,freshness_status=universe_freshness if universe_success else FreshnessStatus.AUXILIARY,
            error_code=None,degraded_mode=False,affected_components=["nq_current_universe","earnings_scope","sec_scope"]),
        ProviderHealth(provider_id="regime",provider_name="Frozen v2 operational regime",category="MACRO_REGIME",configured=True,authenticated=None,entitled=None,
            connection_status=("SUCCESS" if regime_freshness==FreshnessStatus.CURRENT_SCHEDULED else "SUCCESS_STALE") if regime_success else "FALLBACK_OVERLAY_ONLY",
            last_success=regime_last,freshness_status=regime_freshness if regime_success else FreshnessStatus.AUXILIARY,
            error_code=None if regime_success else ErrorCode.DEGRADED,
            error_message_safe=None if regime_success else "검증 운영 레짐 성공 기록 없음 · 방향성 fallback 사용",
            degraded_mode=not bool(regime_success),affected_components=["macro_operational_regime","scenario_context"]),
        ProviderHealth(provider_id="calendar",provider_name="Official multi-source calendar",category="CALENDAR",configured=True,authenticated=None,entitled=True,
            connection_status=("SUCCESS" if calendar_freshness==FreshnessStatus.CURRENT_SCHEDULED else "SUCCESS_STALE") if calendar_success else "IMPLEMENTED_NOT_PROBED",
            last_success=calendar_last,freshness_status=calendar_freshness,error_code=None if calendar_success else ErrorCode.DEGRADED,
            error_message_safe=None if calendar_success else "공식 캘린더 소스별 첫 수집 대기",degraded_mode=not bool(calendar_success),affected_components=["calendar","next_event","event_overlays"]),
        ProviderHealth(provider_id="context",provider_name="Yahoo auxiliary DXY context",category="MARKET_CONTEXT",configured=True,authenticated=None,entitled=None,
            connection_status="IMPLEMENTED_NOT_PROBED",freshness_status=FreshnessStatus.UNAVAILABLE,error_code=ErrorCode.DEGRADED,
            error_message_safe="보조 DXY 첫 수집 대기",degraded_mode=True,affected_components=["macro_dxy","topbar_context"]),
        ProviderHealth(provider_id="weather",provider_name="NOAA CPC degree days",category="ENERGY_WEATHER",configured=True,authenticated=None,entitled=True,
            connection_status=("SUCCESS" if noaa_freshness==FreshnessStatus.CURRENT_SCHEDULED else "SUCCESS_STALE") if noaa_success else "IMPLEMENTED_NOT_PROBED",
            last_success=noaa_last,freshness_status=noaa_freshness,error_code=None if noaa_success else ErrorCode.DEGRADED,
            error_message_safe=None if noaa_success else "NOAA 주간 HDD/CDD 첫 수집 대기",degraded_mode=not bool(noaa_success),affected_components=["ng_fundamentals","ng_scenario"]),
        ProviderHealth(provider_id="cqg", provider_name="CQG", category="MARKET_AND_OPTIONS", configured=False, authenticated=False, entitled=False,
            connection_status="ENTITLEMENT_REQUIRED", freshness_status=FreshnessStatus.ENTITLEMENT_REQUIRED, error_code=ErrorCode.ENTITLEMENT_REQUIRED,
            error_message_safe="실제 계약 시세와 옵션 체인 권한이 필요합니다.", degraded_mode=True, affected_components=["actual_contract_prices","futures_options"]),
        ProviderHealth(provider_id="cme_licensed", provider_name="CME licensed provider", category="MARKET_AND_OPTIONS", configured=False, authenticated=False, entitled=False,
            connection_status="LICENSE_REQUIRED", freshness_status=FreshnessStatus.LICENSE_REQUIRED, error_code=ErrorCode.LICENSE_REQUIRED,
            error_message_safe="라이선스가 연결되지 않았습니다.", degraded_mode=True, affected_components=["actual_contract_prices","futures_options"]),
        ProviderHealth(provider_id="telegram", provider_name="Telegram MTProto", category="NEWS", configured=telegram, authenticated=None, entitled=None,
            connection_status="CONFIGURED_NOT_CONNECTED" if telegram else "NOT_CONFIGURED", freshness_status=FreshnessStatus.UNAVAILABLE,
            error_code=ErrorCode.DEGRADED if telegram else ErrorCode.PROVIDER_NOT_CONFIGURED,
            error_message_safe="실시간 뉴스 연결은 선택 사항이며 현재 오프라인입니다.", degraded_mode=True, affected_components=["realtime_news"]),
        ProviderHealth(provider_id="yahoo_auxiliary", provider_name="Yahoo auxiliary", category="RESEARCH_PRICE", configured=True, authenticated=None, entitled=None,
            connection_status="VERSIONED_RESEARCH_ONLY", freshness_status=FreshnessStatus.AUXILIARY, degraded_mode=False,
            affected_components=["historical_research_charts"]),
    ]
    # Last-good observations survive failures; connection state reflects latest attempts.
    attempts=store.list_provider("health")
    for provider in providers:
        failures=[r for r in attempts if r.get("provider")==provider.provider_id and r.get("status")=="FAILED"]
        if failures:
            provider.connection_status="DEGRADED"
            provider.degraded_mode=True
            provider.error_message_safe="최근 일부 계열 수집 실패 · 마지막 성공 관측 보존"
    aux=store.read("yahoo","DXY")
    if aux:
        context=next(p for p in providers if p.provider_id=="context")
        context.last_success,context.freshness_status=_observation([aux],2)
        context.connection_status="SUCCESS" if context.freshness_status==FreshnessStatus.CURRENT_SCHEDULED else "SUCCESS_STALE"
        context.error_code=None;context.error_message_safe=None;context.degraded_mode=False
        provider=next(p for p in providers if p.provider_id=="yahoo_auxiliary")
        provider.last_success,provider.freshness_status=_observation([aux],2)
        provider.connection_status="SUCCESS" if provider.freshness_status==FreshnessStatus.CURRENT_SCHEDULED else "SUCCESS_STALE"
        provider.affected_components.append("auxiliary_context")
        if any(r.get("provider")=="yahoo" and r.get("status")=="FAILED" for r in attempts):
            provider.connection_status="DEGRADED";provider.degraded_mode=True
    return providers



def option_status(asset: str) -> dict:
    return {"asset": asset, "identity": f"{asset} futures options", "current_chain": "ENTITLEMENT_REQUIRED", "cqg": "INTERFACE_READY_PENDING_ENTITLEMENT",
            "cme": "INTERFACE_READY_PENDING_LICENSE", "history": "LICENSE_REQUIRED", "etf_substitution_allowed": False,
            "metrics": ["ATM IV","25Δ Skew","Put/Call Volume","Put/Call OI","Expected Move","Call Wall candidate","Put Wall candidate","Max Pain","Gamma concentration"],
            "classification_contract": ["OBSERVED","DERIVED","ASSUMPTION_DEPENDENT"]}
