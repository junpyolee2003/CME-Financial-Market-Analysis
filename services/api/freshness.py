"""Freshness translation and safe delay helpers."""
from __future__ import annotations

from datetime import datetime, timezone

from .contracts import FreshnessStatus

FRESHNESS_LABELS_KO = {
    FreshnessStatus.REALTIME_ENTITLED: "실시간",
    FreshnessStatus.DELAYED: "지연",
    FreshnessStatus.STALE: "오래된 데이터",
    FreshnessStatus.AUXILIARY: "보조 데이터",
    FreshnessStatus.EOD: "장 마감 기준",
    FreshnessStatus.CURRENT_SCHEDULED: "최신 공식 발표 기준",
    FreshnessStatus.UNAVAILABLE: "데이터 없음",
    FreshnessStatus.PROVIDER_ERROR: "공급자 오류",
    FreshnessStatus.ENTITLEMENT_REQUIRED: "권한 필요",
    FreshnessStatus.LICENSE_REQUIRED: "라이선스 필요",
}


def label_ko(status: FreshnessStatus | str) -> str:
    return FRESHNESS_LABELS_KO[FreshnessStatus(status)]


def observed_delay_seconds(event_time: datetime | None, *, now: datetime | None = None) -> int | None:
    if event_time is None:
        return None
    if event_time.tzinfo is None:
        event_time = event_time.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    return max(0, int((now - event_time).total_seconds()))
