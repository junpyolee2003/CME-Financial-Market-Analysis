"""Provider boundaries and module-scoped degradation states."""
from __future__ import annotations

import os
from typing import Protocol

from .contracts import ErrorCode, FreshnessStatus, ProviderHealth


class ProviderAdapter(Protocol):
    provider_id: str
    def status(self) -> ProviderHealth: ...


def _configured(*names: str) -> bool:
    return all(bool(os.getenv(name, "").strip()) for name in names)


def provider_registry() -> list[ProviderHealth]:
    fred = _configured("FRED_API_KEY")
    eia = _configured("EIA_API_KEY")
    telegram = _configured("TELEGRAM_API_ID", "TELEGRAM_API_HASH")
    return [
        ProviderHealth(provider_id="fred", provider_name="FRED / ALFRED", category="MACRO", configured=fred, authenticated=None, entitled=True,
            connection_status="CONFIGURED_NOT_PROBED" if fred else "NOT_CONFIGURED", freshness_status=FreshnessStatus.CURRENT_SCHEDULED if fred else FreshnessStatus.UNAVAILABLE,
            error_code=None if fred else ErrorCode.PROVIDER_NOT_CONFIGURED, error_message_safe=None if fred else "FRED 키가 설정되지 않았습니다.", degraded_mode=not fred, affected_components=["macro_current_refresh"]),
        ProviderHealth(provider_id="eia", provider_name="U.S. EIA", category="ENERGY", configured=eia, authenticated=None, entitled=True,
            connection_status="CONFIGURED_NOT_PROBED" if eia else "NOT_CONFIGURED", freshness_status=FreshnessStatus.CURRENT_SCHEDULED if eia else FreshnessStatus.UNAVAILABLE,
            error_code=None if eia else ErrorCode.PROVIDER_NOT_CONFIGURED, error_message_safe=None if eia else "EIA 키가 설정되지 않았습니다.", degraded_mode=not eia, affected_components=["energy_fundamentals"]),
        ProviderHealth(provider_id="cqg", provider_name="CQG", category="MARKET_AND_OPTIONS", configured=False, authenticated=False, entitled=False,
            connection_status="ENTITLEMENT_REQUIRED", freshness_status=FreshnessStatus.ENTITLEMENT_REQUIRED, error_code=ErrorCode.ENTITLEMENT_REQUIRED,
            error_message_safe="실제 계약 시세와 옵션 체인 권한이 필요합니다.", degraded_mode=True, affected_components=["actual_contract_prices","futures_options"]),
        ProviderHealth(provider_id="cme_licensed", provider_name="CME licensed provider", category="MARKET_AND_OPTIONS", configured=False, authenticated=False, entitled=False,
            connection_status="LICENSE_REQUIRED", freshness_status=FreshnessStatus.LICENSE_REQUIRED, error_code=ErrorCode.LICENSE_REQUIRED,
            error_message_safe="라이선스가 연결되지 않았습니다.", degraded_mode=True, affected_components=["actual_contract_prices","futures_options"]),
        ProviderHealth(provider_id="telegram", provider_name="Telegram MTProto", category="NEWS", configured=telegram, authenticated=None, entitled=None,
            connection_status="CONFIGURED_NOT_CONNECTED" if telegram else "NOT_CONFIGURED", freshness_status=FreshnessStatus.DELAYED if telegram else FreshnessStatus.UNAVAILABLE,
            error_code=ErrorCode.DEGRADED if telegram else ErrorCode.PROVIDER_NOT_CONFIGURED,
            error_message_safe="실시간 뉴스 연결은 선택 사항이며 현재 오프라인입니다.", degraded_mode=True, affected_components=["realtime_news"]),
        ProviderHealth(provider_id="yahoo_auxiliary", provider_name="Yahoo auxiliary", category="RESEARCH_PRICE", configured=True, authenticated=None, entitled=None,
            connection_status="VERSIONED_RESEARCH_ONLY", freshness_status=FreshnessStatus.AUXILIARY, degraded_mode=False,
            affected_components=["historical_research_charts"]),
    ]


def option_status(asset: str) -> dict:
    return {"asset": asset, "identity": f"{asset} futures options", "current_chain": "ENTITLEMENT_REQUIRED", "cqg": "INTERFACE_READY_PENDING_ENTITLEMENT",
            "cme": "INTERFACE_READY_PENDING_LICENSE", "history": "LICENSE_REQUIRED", "etf_substitution_allowed": False,
            "metrics": ["ATM IV","25Δ Skew","Put/Call Volume","Put/Call OI","Expected Move","Call Wall candidate","Put Wall candidate","Max Pain","Gamma concentration"],
            "classification_contract": ["OBSERVED","DERIVED","ASSUMPTION_DEPENDENT"]}
