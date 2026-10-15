"""Read-only, secret-free diagnostics for the frozen-v2 operational macro regime.

This module reads the local collector's latest run evidence, without requesting
new data, re-fitting the frozen baseline or calling a broker.  The endpoint
intentionally never returns provider exception strings, env values or raw paths.
"""
from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from services.runtime.store import RuntimeStateStore

_RUN_ID = re.compile(r"[A-Za-z0-9_-]{1,100}\Z")
_SERIES_ID = re.compile(r"[A-Za-z0-9_\-=.]{1,100}\Z")
_ALLOWED_STATES = {
    "SUCCESS", "FAILED", "STALE", "DEGRADED_RETAINED_LAST_GOOD",
    "PARTIAL_SUCCESS", "RUNNING", "NOT_RUN",
}


def _json(path: Path) -> dict:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except (OSError, UnicodeError, ValueError):
        return {}


def _rows(path: Path) -> list[dict]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as source:
            return list(__import__("itertools").islice(csv.DictReader(source), 500))
    except (OSError, UnicodeError, csv.Error):
        return []


def _safe_id(value: Any) -> str | None:
    if not isinstance(value, str) or not _SERIES_ID.fullmatch(value):
        return None
    return value


def _failed(rows: list[dict], *, identifier: str = "series_id") -> list[dict]:
    failures = []
    for row in rows:
        if str(row.get("status", "")).lower() in {"ok", "success", "verified"}:
            continue
        series = _safe_id(row.get(identifier))
        if series:
            failures.append({
                "series_id": series,
                "state": str(row.get("status", "UNKNOWN")).upper()
                if str(row.get("status", "UNKNOWN")).lower() in {"failed", "stale", "missing"}
                else "UNKNOWN",
            })
    return failures


def regime_diagnostics_payload(
    *,
    cache_root: Path | None = None,
    store: RuntimeStateStore | None = None,
) -> dict:
    """Inspect job status, source health and run summaries without exposing secrets."""
    if cache_root is None:
        from src.dashboard.common import load_config
        cache_root = load_config()["cache_root"]
    cache_root = Path(cache_root)
    store = store or RuntimeStateStore()
    job = store.read("health", "JOB_regime") or {}
    last = _json(cache_root / "latest.json")
    job_json = _json(cache_root / "job.json")
    run_id = last.get("run_id")
    # latest.json is only published at the end of a run. Prefer the job's
    # in-progress or failed run folder so an ongoing problem is not hidden by
    # a previous day's successful/partial manifest.
    in_progress_id = job_json.get("run_id")
    if (isinstance(in_progress_id, str) and _RUN_ID.fullmatch(in_progress_id)
            and job_json.get("state") in {"queued", "running", "partial", "complete", "failed"}
            and (cache_root / "runs" / in_progress_id).is_dir()):
        run_id = in_progress_id
    if not isinstance(run_id, str) or not _RUN_ID.fullmatch(run_id):
        run_id = None
    run_dir = cache_root / "runs" / run_id if run_id else None

    status = _rows(run_dir / "status.csv") if run_dir else []
    vintages = _rows(run_dir / "vintage_status.csv") if run_dir else []
    manual = _rows(run_dir / "manual" / "_status.csv") if run_dir else []
    manifest = _json(run_dir / "manifest.json") if run_dir else {}
    regime = manifest.get("regime")
    regime = regime if isinstance(regime, dict) else {}
    last_good = _json(cache_root / "last_regime.json")
    good_id = last_good.get("run_id")
    if not isinstance(good_id, str) or not _RUN_ID.fullmatch(good_id):
        good_id = None
    good_summary = _json(cache_root / "runs" / good_id / "regime" / "summary.json") if good_id else {}

    failed_inputs = _failed(status)
    required_input_failures = [row for row in failed_inputs if next(
        (str(source.get("model_input")).lower() == "true"
         for source in status if source.get("series_id") == row["series_id"]), False
    )]
    vintage_failures = _failed(vintages)
    missing_manual = [
        {
            "series_id": _safe_id(row.get("series_id")),
            "status": str(row.get("status") or "UNKNOWN").upper(),
            "expected_reference_month": row.get("expected_reference_month") or None,
            "latest_reference_month": row.get("latest_reference_month") or None,
            "action": "MANUAL_UPDATE_REQUIRED",
        }
        for row in manual
        if str(row.get("eligible_for_regime", "")).lower() not in {"true", "1"}
        and _safe_id(row.get("series_id"))
    ]

    # Never disclose raw exception messages, local paths, tokens or raw manifest.
    if job.get("latest_status") == "RUNNING" and not manifest:
        overall = "COLLECTING_OR_CALCULATING"
    elif required_input_failures or vintage_failures or missing_manual:
        overall = "INPUTS_BLOCKED"
    elif str(regime.get("status") or "").lower() == "ok":
        overall = "MODEL_COMPUTED"
    elif str(regime.get("status") or "").lower() == "blocked":
        overall = "MODEL_VALIDATION_BLOCKED"
    elif job.get("latest_status") == "RUNNING":
        overall = "COLLECTING_OR_CALCULATING"
    elif job.get("latest_status") in {"FAILED", "DEGRADED_RETAINED_LAST_GOOD"}:
        overall = "FAILED_NO_DETAILED_RUN"
    else:
        overall = "NO_COMPLETE_RUN_EVIDENCE"

    diagnostics = {
        "schema_version": "1.0",
        "read_only": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": overall,
        "scheduler": {
            "latest_status": job.get("latest_status") if job.get("latest_status") in _ALLOWED_STATES else "UNKNOWN",
            "last_attempt": job.get("last_attempt"),
            "last_successful_update": job.get("last_successful_update"),
            "next_due": job.get("next_due"),
        },
        "last_attempt": {
            "run_id": run_id,
            "requested_as_of": manifest.get("as_of") if isinstance(manifest.get("as_of"), str) else None,
            "run_state": job_json.get("state") if job_json.get("state") in {"queued", "running", "partial", "complete", "failed", "interrupted"} else "UNKNOWN",
            "regime_status": regime.get("status") if regime.get("status") in {"ok", "blocked"} else "UNKNOWN",
            "source_rows": len(status),
            "source_failed_count": len(failed_inputs),
            "required_model_input_failures": required_input_failures,
            "auxiliary_input_failures": [x for x in failed_inputs if x not in required_input_failures],
            "vintage_failures": vintage_failures,
            "manual_inputs_needing_update": missing_manual,
        },
        "last_good": {
            "run_id": good_id,
            "effective_date": good_summary.get("effective_date") if good_summary.get("status") == "ok" else None,
            "recorded_at": good_summary.get("recorded_at") if good_summary.get("status") == "ok" else None,
        },
        "external_blockers": {
            "MOVE": "EODHD_ENTITLEMENT_OR_LATEST_OBSERVATION_VERIFY",
            "ISM_MFG": "OFFICIAL_CURRENT_INPUT_OR_GOVERNED_MANUAL_UPDATE_VERIFY",
            "ISM_SVC": "OFFICIAL_CURRENT_INPUT_OR_GOVERNED_MANUAL_UPDATE_VERIFY",
        },
        "limitations": [
            "Collector runtime evidence, not proof of fresh underlying observations.",
            "Missing source failure rows mean not diagnosed, not success.",
            "No provider credentials, URLs with tokens, absolute file paths or raw exception details are returned.",
            "Frozen research is never overwritten, and no broker functions are called.",
        ],
    }
    return diagnostics
