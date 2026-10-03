"""Canonical API contracts shared by governed analytical modules."""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class FreshnessStatus(StrEnum):
    REALTIME_ENTITLED = "REALTIME_ENTITLED"
    DELAYED = "DELAYED"
    STALE = "STALE"
    AUXILIARY = "AUXILIARY"
    EOD = "EOD"
    CURRENT_SCHEDULED = "CURRENT_SCHEDULED"
    UNAVAILABLE = "UNAVAILABLE"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    ENTITLEMENT_REQUIRED = "ENTITLEMENT_REQUIRED"
    LICENSE_REQUIRED = "LICENSE_REQUIRED"


class ErrorCode(StrEnum):
    PROVIDER_NOT_CONFIGURED = "PROVIDER_NOT_CONFIGURED"
    AUTH_FAILED = "AUTH_FAILED"
    ENTITLEMENT_REQUIRED = "ENTITLEMENT_REQUIRED"
    LICENSE_REQUIRED = "LICENSE_REQUIRED"
    NETWORK_ERROR = "NETWORK_ERROR"
    RATE_LIMITED = "RATE_LIMITED"
    STALE_DATA = "STALE_DATA"
    SCHEMA_CHANGED = "SCHEMA_CHANGED"
    NO_DATA = "NO_DATA"
    DEGRADED = "DEGRADED"


class SafeError(BaseModel):
    code: ErrorCode
    message_ko: str
    retryable: bool = False


class DataEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: str = "1.0"
    dataset_id: str
    component_id: str
    asset: str | None = None
    category: str
    value: float | str | bool | None = None
    payload: Any = None
    provider: str
    source_role: str
    source_tier: str
    event_time: datetime | None
    received_at: datetime | None
    computed_at: datetime
    last_successful_update: datetime | None
    last_update_attempt: datetime | None
    declared_delay_seconds: int | None
    observed_delay_seconds: int | None
    freshness_status: FreshnessStatus
    freshness_label_ko: str
    entitlement_status: str
    data_quality_status: str
    validation_status: str
    historical_or_current: Literal["CURRENT", "HISTORICAL_RESEARCH", "FROZEN_RECONSTRUCTION", "UNAVAILABLE"]
    pit_status: str
    lookahead_status: str
    production_readiness: str
    error_state: SafeError | None = None


class ProviderHealth(BaseModel):
    provider_id: str
    provider_name: str
    category: str
    configured: bool
    authenticated: bool | None
    entitled: bool | None
    connection_status: str
    last_success: datetime | None = None
    last_attempt: datetime | None = None
    latency_ms: float | None = None
    freshness_status: FreshnessStatus
    error_code: ErrorCode | None = None
    error_message_safe: str | None = None
    degraded_mode: bool
    affected_components: list[str]


class AssetIdentity(BaseModel):
    asset_id: Literal["NQ", "GC", "SI", "CL", "NG"]
    display_name_ko: str
    display_name_en: str
    exchange: str
    standard_symbol: str
    micro_symbol: str
    asset_class: str
    price_unit: str
    preferred_current_contract_role: Literal["ACTUAL_CURRENT_CONTRACT"]
    options_identity: str
    chart_group: str
    driver_profile_id: str
    production_status: str
    current_contract_status: str
    auxiliary_research_symbol: str


class ChartDataset(BaseModel):
    dataset_id: str
    display_name_ko: str
    display_name_en: str
    asset_or_macro_group: str
    chart_available: bool
    chart_types_supported: list[Literal["CANDLE", "LINE"]]
    available_intervals: list[str]
    ohlc_available: bool
    volume_available: bool
    indicator_compatible: bool
    compare_supported: bool
    event_overlay_supported: bool
    options_overlay_supported: bool
    provider_id: str
    source_role: str
    update_mode: str
    update_cadence: str
    freshness_status: FreshnessStatus
    AUTO_UPDATE_CAPABLE: bool
    automatic_update_status: str
    provider_hook_status: str
    data_presence_status: str
    TEAM_PORTABLE: bool
    production_readiness: str


class ScalarPoint(BaseModel):
    event_time: datetime
    value: float


class ChartBar(BaseModel):
    dataset_id: str
    asset: str
    symbol: str
    contract: str
    interval: str
    event_time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float | None
    provider: str
    source_role: str
    freshness_status: FreshnessStatus
    is_actual_contract: bool
    is_continuous_research_series: bool
    data_quality_status: str


class IndicatorDefinition(BaseModel):
    indicator_id: str
    label_ko: str
    label_en: str
    default_parameters: dict[str, float | int]
    supported_data_types: list[str]
    render_location: Literal["OVERLAY", "LOWER_PANEL"]
    python_engine_source: str
    validation_status: str


class DrawingContract(BaseModel):
    drawing_id: str
    user_scope: str
    dataset_id: str
    interval: str
    drawing_type: Literal["trendline", "horizontal_line", "vertical_line", "parallel_channel", "fibonacci", "rectangle", "measurement", "text"]
    anchors: list[dict[str, float | str]]
    created_at: datetime
    updated_at: datetime
    source_class: Literal["SYSTEM_GENERATED", "USER_GENERATED"]


class ComponentState(BaseModel):
    component_id: str
    asset: str
    status: str
    historical_or_current: Literal["CURRENT_OPERATIONAL_STATE","HISTORICAL_RESEARCH_EVIDENCE","UNAVAILABLE"]
    as_of: datetime | None = None
    event_time: datetime | None = None
    received_at: datetime | None = None
    computed_at: datetime
    provider: str
    source_role: str
    freshness_status: FreshnessStatus
    freshness_label_ko: str
    auto_update_capable: bool
    automatic_update_status: str
    research_status: str
    validation_status: str
    pit_status: str
    lookahead_status: str
    data_quality_status: str
    payload: dict[str, Any] | list[Any] | None = None
    limitations: list[str] = Field(default_factory=list)
    error_state: SafeError | None = None


class AssetState(BaseModel):
    schema_version: str = "1.0"
    asset_id: Literal["NQ","GC","SI","CL","NG"]
    standard_symbol: str
    micro_symbol: str
    as_of: datetime
    computed_at: datetime
    current_contract: dict[str, Any]
    current_state: ComponentState
    macro: ComponentState
    fundamentals: ComponentState
    market_drivers: ComponentState
    technical: ComponentState
    curve: ComponentState
    positioning: ComponentState
    options: ComponentState
    cross_asset: ComponentState
    events: ComponentState
    historical_evidence: ComponentState
    scenario_inputs: ComponentState
    monthly_outlook: ComponentState
    strategy: ComponentState
    provider_health: list[ProviderHealth]
    component_status: dict[str,str]
    overall_data_status: str


class CalendarEvent(BaseModel):
    event_id: str
    event_type: str
    title_ko: str
    scheduled_time: datetime | None
    timezone: str | None
    status: str
    prior: float | str | None = None
    consensus: float | str | None = None
    actual: float | str | None = None
    revised: float | str | None = None
    surprise: float | str | None = None
    affected_assets: list[str] = Field(default_factory=list)
    importance: str
    source: str
    source_role: str
    verification_status: str
    transmission: str | None = None
    scenario_link_status: str
    chart_marker_status: str
