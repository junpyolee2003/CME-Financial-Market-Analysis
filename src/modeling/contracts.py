from __future__ import annotations

from datetime import datetime
from typing import Any
from pydantic import BaseModel,Field


class FeatureCandidate(BaseModel):
    feature_id: str; asset: str; feature_family: str; economic_role: str
    provider_source_candidate: str; exact_source_identity: str; raw_or_derived: str
    data_frequency: str; release_frequency: str; candidate_transformations: list[str]
    historical_start: str | None; historical_end: str
    available_at_rule: str; revision_policy: str; vintage_status: str; PIT_status: str
    lookahead_risk: str; current_auto_update_status: str; historical_research_status: str
    allowed_horizons: list[str]; model_eligibility: str; source_role: str; limitations: str


class EventRecord(BaseModel):
    event_id: str; event_family: str; event_subtype: str; title: str
    jurisdiction: str="US"; policy_domain: str; stage: str; status: str
    scheduled_at: datetime | None=None; announced_at: datetime | None=None
    available_at: datetime | None=None; effective_at: datetime | None=None
    timezone: str | None=None; scheduled_time_kst: datetime | None=None
    official_source: str; source_url_or_identity: str; source_role: str
    verification_status: str; scheduled_in_advance: bool=False; result_known: bool=False
    result_available_at: datetime | None=None; affected_assets: list[str]=Field(default_factory=list)
    transmission_channels: list[str]=Field(default_factory=list)
    prior: float | str | None=None; consensus: float | str | None=None
    actual: float | str | None=None; revised: float | str | None=None; surprise: float | str | None=None
    importance_method: str="RULE_BASED_NON_DIRECTIONAL"; sample_status: str="UNASSESSED"
    PIT_status: str="PIT_UNCLEAR"; lookahead_risk: str="MEDIUM"; model_eligibility: str="EVENT_CONTEXT_ONLY"
    historical_or_current: str="HISTORICAL"; limitations: list[str]=Field(default_factory=list)
    directional_effect: None=None

    def validate_pit(self) -> None:
        if self.result_known and self.result_available_at is None: raise ValueError("known result requires result_available_at")
        if self.result_known and self.available_at and self.result_available_at and self.available_at<self.result_available_at: raise ValueError("result cannot be exposed before result_available_at")


class ModelingRowContract(BaseModel):
    asset: str; observation_time: datetime; feature_cutoff_time: datetime; target_reference_time: datetime
    regime: str | None=None; feature_lineage: dict[str,Any]=Field(default_factory=dict); PIT_flags: list[str]=Field(default_factory=list)
    event_state_fields: dict[str,Any]=Field(default_factory=dict)
    target_5d: float | None=None; target_10d: float | None=None; target_20d: float | None=None
    target_ME0: float | None=None; target_ME1: float | None=None; target_ME2: float | None=None; target_ME3: float | None=None
    research_or_oos: str; valid_for_model_development: bool
