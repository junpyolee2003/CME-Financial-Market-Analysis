"""Runtime directory bootstrap and system health assembly."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .providers import provider_registry
from .registry import ROOT
from services.runtime.update_manager import automated_dataset_ids
from services.runtime.store import RuntimeStateStore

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
    store=RuntimeStateStore(); providers={name:store.list_provider(name) for name in ["fred","eia","cftc","sec"]}
    successes=sum(len(items) for items in providers.values())
    return {"status":"OPERATIONAL" if successes else "READY_NO_SUCCESSFUL_COLLECTION_YET","scheduler":"IMPLEMENTED_SOURCE_AWARE",
        "auto_update_capable_count":len(automated_dataset_ids()),"successful_runtime_dataset_count":successes,
        "providers":{name:{"successful_datasets":len(items),"last_successful_update":max((item.get("last_successful_update","") for item in items),default=None)} for name,items in providers.items()},
        "frozen_baseline_overwrite_allowed":False,"runtime_store":"data/runtime/providers","atomic_writes":True}
