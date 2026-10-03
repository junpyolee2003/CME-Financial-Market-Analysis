from __future__ import annotations

from pathlib import Path
import yaml
from .contracts import FeatureCandidate

ROOT=Path(__file__).resolve().parents[2]


def _load(name: str) -> dict:
    payload=yaml.safe_load((ROOT/"config"/name).read_text(encoding="utf-8"))
    if payload.get("schema_version")!=1: raise ValueError(f"unsupported schema: {name}")
    return payload


def load_feature_registry() -> list[FeatureCandidate]:
    payload=_load("part6_candidate_features_v1.yaml");defaults=payload["defaults"];rows=[]
    for item in payload["candidates"]:
        merged={**defaults,**item};merged["historical_end"]=str(merged["historical_end"])
        # YAML legitimately parses all-numeric CFTC market codes as integers.
        # Preserve the canonical identity in the registry's string contract.
        merged["exact_source_identity"]=str(merged["exact_source_identity"])
        rows.append(FeatureCandidate.model_validate(merged))
    ids=[row.feature_id for row in rows]
    if len(ids)!=len(set(ids)): raise ValueError("duplicate feature_id")
    return rows


def load_event_registry() -> dict: return _load("part6_event_registry_v1.yaml")
def load_modeling_config() -> dict: return _load("part6a_modeling_v1.yaml")
def load_source_availability_registry() -> dict: return _load("part6a_source_availability_v1.yaml")
