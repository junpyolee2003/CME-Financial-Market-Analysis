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
    jobs=contract["jobs"]
    completed=sum(job["latest_status"] in {"SUCCESS","PARTIAL_SUCCESS","FAILED","DEGRADED_RETAINED_LAST_GOOD"} for job in jobs)
    successful=sum(job["latest_status"] in {"SUCCESS","PARTIAL_SUCCESS"} for job in jobs)
    # 'OPERATIONAL' requires a fresh, explicitly successful run of every
    # scheduled component, not one success among eleven or a retained old value.
    healthy=all(job["latest_status"] == "SUCCESS" and job["freshness_status"] == "CURRENT_SCHEDULED" for job in jobs)
    status="OPERATIONAL" if healthy else "PARTIAL_OPERATIONAL" if successful else "DEGRADED_NO_CURRENT_UPDATES" if completed else "READY_NO_SUCCESSFUL_COLLECTION_YET"
    unhealthy=[job["provider_job_id"] for job in jobs if job["latest_status"] != "SUCCESS" or job["freshness_status"] != "CURRENT_SCHEDULED"]
    return {"status":status,"scheduler":"IMPLEMENTED_SOURCE_AWARE",
        "scheduler_heartbeat": scheduler_heartbeat(),
        "scheduled_job_count":len(jobs),"jobs_with_completed_attempt":completed,
        "jobs_with_successful_update":successful,"all_scheduled_jobs_healthy":healthy,
        "unhealthy_job_ids":unhealthy,
        "automation_contract":contract,"frozen_baseline_overwrite_allowed":False,
        "runtime_store":"data/runtime/providers","atomic_writes":True}


def scheduler_heartbeat():
    from services.runtime.clocks import utc
    record=RuntimeStateStore().read("health","SCHEDULER_HEARTBEAT") or {}
    stamp=utc(record.get("heartbeat_at"))
    live=record.get("mode")=="SERVE" and stamp is not None and 0<=(datetime.now(timezone.utc)-stamp).total_seconds()<=20
    return {**record,"status":"SERVE_HEARTBEAT_RECENT" if live else "NO_RECENT_SERVE_HEARTBEAT", "process_liveness_guaranteed":False}
