"""Canonical runtime automation contract and scheduler health ledger."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .store import RuntimeStateStore


JOB_CONTRACTS: dict[str, dict[str, Any]] = {
    "calendar": {"classification": "AUTO", "cadence_seconds": 3600, "scope": "Official economic, earnings, policy and geopolitical schedules"},
    "market": {"classification": "AUTO", "cadence_seconds": 900, "scope": "Yahoo auxiliary NQ/GC/SI/CL/NG and cross-asset daily bars"},
    "fast_market": {"classification": "AUTO_DERIVED", "cadence_seconds": 60, "scope": "Binance TradFi proxy intraday momentum/volatility overlay; never CME execution price"},
    "context": {"classification": "AUTO", "cadence_seconds": 21600, "scope": "Yahoo auxiliary completed-EOD DXY context"},
    "fred": {"classification": "AUTO", "cadence_seconds": 21600, "scope": "FRED current macro series"},
    "eia": {"classification": "AUTO", "cadence_seconds": 86400, "scope": "EIA energy fundamentals"},
    "cftc": {"classification": "AUTO", "cadence_seconds": 86400, "scope": "CFTC positioning"},
    "universe": {"classification": "AUTO", "cadence_seconds": 86400, "scope": "Current NDX official/proxy universe"},
    "sec": {"classification": "AUTO", "cadence_seconds": 86400, "scope": "SEC mapping and current-company facts"},
    "regime": {"classification": "AUTO_DERIVED", "cadence_seconds": 86400, "scope": "Frozen-calibration validated operational extension"},
    "weather": {"classification": "AUTO", "cadence_seconds": 86400, "scope": "Official NOAA weekly HDD/CDD context for NG"},
}


def _utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _statuses(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item.get("status") or "") for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        nested = [str(item.get("status") or "") for item in value.values() if isinstance(item, dict)]
        return [str(value.get("status") or ""), *nested]
    return []


def _error_types(value: Any) -> list[str]:
    if isinstance(value,list):
        return [str(item.get("error_type")) for item in value if isinstance(item,dict) and item.get("error_type")]
    if isinstance(value,dict):
        direct=[str(value.get("error_type"))] if value.get("error_type") else []
        return direct+[str(item.get("error_type")) for item in value.values() if isinstance(item,dict) and item.get("error_type")]
    return []


def record_job_attempt(store: RuntimeStateStore, job_id: str, attempted: str) -> None:
    contract = JOB_CONTRACTS[job_id]
    prior = store.read("health", f"JOB_{job_id}") or {}
    store.write("health", f"JOB_{job_id}", {
        **prior,
        "provider": job_id,
        "job_id": job_id,
        "dataset_id": f"JOB_{job_id.upper()}",
        "classification": contract["classification"],
        "dataset_component_scope": contract["scope"],
        "cadence_seconds": contract["cadence_seconds"],
        "last_attempt": attempted,
        "next_due": (datetime.fromisoformat(attempted) + timedelta(seconds=contract["cadence_seconds"])).isoformat(),
        "latest_status": "RUNNING",
        "latest_error_type": None,
        "retained_last_good": bool(prior.get("last_successful_update")),
    })


def record_job_result(
    store: RuntimeStateStore,
    job_id: str,
    attempted: str,
    result: Any = None,
    error: Exception | None = None,
) -> None:
    contract = JOB_CONTRACTS[job_id]
    prior = store.read("health", f"JOB_{job_id}") or {}
    statuses = [status.upper() for status in _statuses(result) if status]
    errors=_error_types(result)
    # A completed job is successful only when a source explicitly reports success.
    # Empty results, unknown statuses and supplier-access failures must never turn green.
    success_codes = {"SUCCESS", "VERIFIED_FUTURE_SCHEDULE", "VERIFIED_NO_FUTURE_SCHEDULE"}
    failure_codes = {"FAILED", "SOURCE_ERROR", "PROVIDER_UNAVAILABLE", "UNAVAILABLE", "BLOCKED"}
    failed = error is not None or any(status in failure_codes for status in statuses)
    retained = any("RETAINED" in status for status in statuses) or (failed and bool(prior.get("last_successful_update")))
    any_success = any(status in success_codes or status == "PARTIAL_SUCCESS" for status in statuses)
    if error is not None:
        latest_status = "FAILED"
    elif failed and any_success:
        latest_status = "PARTIAL_SUCCESS"
    elif failed:
        latest_status = "FAILED"
    elif retained:
        latest_status = "DEGRADED_RETAINED_LAST_GOOD"
    elif "PARTIAL_SUCCESS" in statuses:
        latest_status = "PARTIAL_SUCCESS"
    elif any_success:
        latest_status = "SUCCESS"
    else:
        latest_status = "FAILED"
    completed = datetime.now(timezone.utc).isoformat()
    successful = latest_status in {"SUCCESS", "PARTIAL_SUCCESS"}
    store.write("health", f"JOB_{job_id}", {
        "provider": job_id,
        "job_id": job_id,
        "dataset_id": f"JOB_{job_id.upper()}",
        "classification": contract["classification"],
        "dataset_component_scope": contract["scope"],
        "cadence_seconds": contract["cadence_seconds"],
        "last_attempt": attempted,
        "last_successful_update": completed if successful else prior.get("last_successful_update"),
        "next_due": (datetime.fromisoformat(attempted) + timedelta(seconds=contract["cadence_seconds"])).isoformat(),
        "latest_status": latest_status,
        "latest_error_type": type(error).__name__ if error else (errors[0] if errors else next((status for status in statuses if status in failure_codes), None) or ("NO_EXPLICIT_SUCCESS" if latest_status == "FAILED" else None)),
        "freshness_status": "CURRENT_SCHEDULED" if successful else ("STALE_RETAINED" if retained else "UNAVAILABLE"),
        "retained_last_good": retained,
        "completed_at": completed,
    })


def canonical_automation_status(store: RuntimeStateStore | None = None) -> dict:
    store = store or RuntimeStateStore()
    now = datetime.now(timezone.utc)
    jobs = []
    for job_id, contract in JOB_CONTRACTS.items():
        record = store.read("health", f"JOB_{job_id}") or {}
        success = _utc(record.get("last_successful_update"))
        age = (now - success).total_seconds() if success else None
        freshness = record.get("freshness_status")
        if success:
            freshness = "CURRENT_SCHEDULED" if age <= contract["cadence_seconds"] * 2 else "STALE"
        elif not freshness:
            freshness = "UNAVAILABLE"
        jobs.append({
            "provider_job_id": job_id,
            "classification": contract["classification"],
            "cadence_seconds": contract["cadence_seconds"],
            "last_attempt": record.get("last_attempt"),
            "last_successful_update": record.get("last_successful_update"),
            "next_due": record.get("next_due"),
            "next_run": record.get("next_due"),
            "latest_status": record.get("latest_status", "NOT_RUN"),
            "latest_error_type": record.get("latest_error_type"),
            "freshness_status": freshness,
            "age_seconds": age,
            "retained_last_good": bool(record.get("retained_last_good")),
            "dataset_component_scope": contract["scope"],
        })
    dataset_rows = []
    for record in store.list_provider("health"):
        if str(record.get("dataset_id", "")).startswith("JOB_"):
            continue
        status = str(record.get("status") or record.get("latest_status") or "UNKNOWN")
        dataset_rows.append({
            "provider_job_id": record.get("provider"),
            "dataset_id": record.get("dataset_id"),
            "classification": JOB_CONTRACTS.get(str(record.get("provider")), {}).get("classification", "AUTO"),
            "cadence_seconds": record.get("update_cadence_seconds"),
            "last_attempt": record.get("last_attempt"),
            "last_successful_update": record.get("last_successful_update"),
            "next_due": record.get("next_retry_at"),
            "latest_status": status,
            "latest_error_type": record.get("error_type"),
            "freshness_status": record.get("freshness_status") or ("STALE_RETAINED" if "RETAINED" in status else "CURRENT_SCHEDULED" if status == "SUCCESS" else "UNAVAILABLE"),
            "retained_last_good": "RETAINED" in status or (status == "FAILED" and bool(record.get("last_successful_update"))),
            "dataset_component_scope": record.get("dataset_id"),
            "source_timestamp": record.get("source_timestamp"),
            "received_at": record.get("received_at"),
            "error_message_safe": record.get("error_message_safe"),
        })
    return {
        "schema_version": "2.0",
        "generated_at": now.isoformat(),
        "allowed_classifications": ["AUTO", "AUTO_DERIVED", "FROZEN", "PROVIDER_REQUIRED", "SOURCE_GAP", "STATIC"],
        "jobs": jobs,
        "datasets": dataset_rows,
    }
