"""Runtime directory bootstrap and system health assembly."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .providers import provider_registry
from .registry import ROOT
from services.runtime.store import RuntimeStateStore
from services.runtime.automation_status import canonical_automation_status

RUNTIME_DIRS=[ROOT/"data/runtime/terminal",ROOT/"data/cache/terminal",ROOT/"data/runtime/provider"]


def ensure_runtime_dirs() -> list[str]:
    for path in RUNTIME_DIRS: path.mkdir(parents=True,exist_ok=True)
    return [str(p.relative_to(ROOT)) for p in RUNTIME_DIRS]


def health_payload() -> dict:
    dirs=ensure_runtime_dirs(); providers=provider_registry()
    return {"status":"ok","schema_version":"1.0","service":"governed-analysis-api","api_version":"v1","checked_at":datetime.now(timezone.utc).isoformat(),
            "runtime_directories":dirs,"provider_summary":{"total":len(providers),"degraded":sum(p.degraded_mode for p in providers)},"secrets_exposed":False}


def system_status_payload() -> dict:
    providers=provider_registry()
    return {"status":"DEGRADED_OPERATIONAL","application_available":True,"automatic_update_architecture":"CONTRACT_AND_PROVIDER_HOOKS_READY",
            "update_modes":["STREAM","FAST_POLL","EVENT_TRIGGERED","SCHEDULED","VERSIONED_RESEARCH"],
            "providers":[p.model_dump(mode="json") for p in providers],"module_scoped_degradation":True,
            "news":{"status":"공급자 미연결" if next(p for p in providers if p.provider_id=="telegram").degraded_mode else "연결됨"},
            "market":{"status":"현재 실제 계약 시세 공급자 미연결","mock_market_data":False}}


def runtime_status_payload() -> dict:
    contract=canonical_automation_status()
    completed=sum(job["latest_status"] in {"SUCCESS","PARTIAL_SUCCESS","DEGRADED_RETAINED_LAST_GOOD"} for job in contract["jobs"])
    return {"status":"OPERATIONAL" if completed else "READY_NO_SUCCESSFUL_COLLECTION_YET","scheduler":"IMPLEMENTED_SOURCE_AWARE",
        "scheduled_job_count":len(contract["jobs"]),"jobs_with_completed_attempt":completed,
        "automation_contract":contract,"frozen_baseline_overwrite_allowed":False,
        "runtime_store":"data/runtime/providers","atomic_writes":True}
