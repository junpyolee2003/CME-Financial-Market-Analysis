"""Offline tests for safe macro regime diagnostic lookup (no network or orders)."""
from __future__ import annotations

import asyncio
import csv
import json

import httpx

from services.runtime.regime_diagnostics import regime_diagnostics_payload
from services.runtime.store import RuntimeStateStore
from services.api.app import app


def _write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf-8")


def _write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _evidence(cache):
    run_id = "20261015T012200_deadbeef"
    _write_json(cache / "latest.json", {"run_id": run_id})
    _write_json(cache / "job.json", {
        "state": "partial",
        "message": "PRIVATE_TOKEN_SHOULD_NOT_LEAK",
        "pid": 123,
    })
    _write_json(cache / "runs" / run_id / "manifest.json", {
        "as_of": "2026-10-15",
        "regime": {"status": "blocked", "message": "PRIVATE_TOKEN_SHOULD_NOT_LEAK"},
        "config_snapshot": "PRIVATE_TOKEN_SHOULD_NOT_LEAK",
    })
    _write_csv(cache / "runs" / run_id / "status.csv", [
        {"series_id": "MOVE", "status": "failed", "model_input": "True", "message": "PRIVATE_TOKEN_SHOULD_NOT_LEAK"},
        {"series_id": "NQ", "status": "ok", "model_input": "True", "message": ""},
        {"series_id": "WHEAT_AUX", "status": "stale", "model_input": "False", "message": "PRIVATE_TOKEN_SHOULD_NOT_LEAK"},
    ])
    _write_csv(cache / "runs" / run_id / "vintage_status.csv", [
        {"series_id": "GDP", "status": "failed", "message": "PRIVATE_TOKEN_SHOULD_NOT_LEAK"},
        {"series_id": "PCEPI", "status": "ok", "message": ""},
    ])
    _write_csv(cache / "runs" / run_id / "manual" / "_status.csv", [
        {"series_id": "ISM_Manufacturing_PMI", "status": "stale",
         "eligible_for_regime": "False", "expected_reference_month": "2026-09",
         "latest_reference_month": "2026-08", "message": "PRIVATE_TOKEN_SHOULD_NOT_LEAK"},
        {"series_id": "ISM_Services_PMI", "status": "ok",
         "eligible_for_regime": "True", "expected_reference_month": "2026-09",
         "latest_reference_month": "2026-09", "message": ""},
    ])
    _write_json(cache / "last_regime.json", {"run_id": "20261004T100000_good"})
    _write_json(cache / "runs" / "20261004T100000_good" / "regime" / "summary.json", {
        "status": "ok", "effective_date": "2026-10-02",
        "recorded_at": "2026-10-04T10:00:00+00:00",
        "raw_secret": "PRIVATE_TOKEN_SHOULD_NOT_LEAK",
    })
    return run_id


def test_diagnostic_lists_blocked_required_and_auxiliary_without_secrets(tmp_path):
    run_id = _evidence(tmp_path)
    store = RuntimeStateStore(tmp_path / "runtime")
    store.write("health", "JOB_regime", {
        "latest_status": "FAILED", "last_attempt": "2026-10-15T01:22:00+00:00"
    })
    result = regime_diagnostics_payload(cache_root=tmp_path, store=store)
    assert result["status"] == "INPUTS_BLOCKED"
    assert result["last_attempt"]["run_id"] == run_id
    assert result["last_attempt"]["required_model_input_failures"] == [{"series_id": "MOVE", "state": "FAILED"}]
    assert result["last_attempt"]["auxiliary_input_failures"] == [{"series_id": "WHEAT_AUX", "state": "STALE"}]
    assert result["last_attempt"]["vintage_failures"] == [{"series_id": "GDP", "state": "FAILED"}]
    assert result["last_attempt"]["manual_inputs_needing_update"][0]["series_id"] == "ISM_Manufacturing_PMI"
    assert result["last_good"]["effective_date"] == "2026-10-02"
    assert "PRIVATE_TOKEN_SHOULD_NOT_LEAK" not in json.dumps(result)


def test_diagnostic_handles_missing_and_malicious_pointers(tmp_path):
    result = regime_diagnostics_payload(cache_root=tmp_path, store=RuntimeStateStore(tmp_path / "runtime"))
    assert result["status"] == "NO_COMPLETE_RUN_EVIDENCE"
    assert result["last_attempt"]["run_id"] is None
    _write_json(tmp_path / "latest.json", {"run_id": "../../.env"})
    result = regime_diagnostics_payload(cache_root=tmp_path, store=RuntimeStateStore(tmp_path / "runtime"))
    assert result["last_attempt"]["run_id"] is None


def test_diagnostic_computed_model_can_be_separate_from_job_failure(tmp_path):
    run_id = "20261015T012200_ok"
    _write_json(tmp_path / "latest.json", {"run_id": run_id})
    _write_json(tmp_path / "runs" / run_id / "manifest.json", {
        "as_of": "2026-10-15", "regime": {"status": "ok", "recorded_at": "2026-10-15T01:22:00+00:00"}
    })
    result = regime_diagnostics_payload(cache_root=tmp_path, store=RuntimeStateStore(tmp_path / "runtime"))
    assert result["status"] == "MODEL_COMPUTED"


def test_diagnostic_endpoint_is_read_only(monkeypatch, tmp_path):
    monkeypatch.setattr("src.dashboard.common.load_config", lambda: {"cache_root": tmp_path})
    async def call():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.get("/api/v1/runtime/regime-diagnostics")
    response = asyncio.run(call())
    assert response.status_code == 200
    data = response.json()
    assert data["read_only"] is True
    assert "external_blockers" in data
    assert "api_key" not in json.dumps(data).lower()


def test_diagnostic_prefers_current_unfinished_run_over_previous_latest(tmp_path):
    current = "20261015T012300_current"
    previous = "20261014T010000_previous"
    _write_json(tmp_path / "latest.json", {"run_id": previous})
    _write_json(tmp_path / "job.json", {"state": "running", "run_id": current})
    _write_json(tmp_path / "runs" / previous / "manifest.json", {
        "as_of": "2026-10-14", "regime": {"status": "ok"}
    })
    _write_csv(tmp_path / "runs" / current / "status.csv", [
        {"series_id": "MOVE", "status": "failed", "model_input": "True"}
    ])
    store = RuntimeStateStore(tmp_path / "runtime")
    store.write("health", "JOB_regime", {"latest_status": "RUNNING"})
    result = regime_diagnostics_payload(cache_root=tmp_path, store=store)
    assert result["last_attempt"]["run_id"] == current
    assert result["last_attempt"]["required_model_input_failures"] == [
        {"series_id": "MOVE", "state": "FAILED"}
    ]


def test_partial_auxiliary_failure_does_not_discard_new_validated_regime(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from services.runtime import regime as regime_module
    from services.runtime.update_manager import UpdateManager
    from services.runtime.automation_status import record_job_result

    store = RuntimeStateStore(tmp_path / "runtime")
    monkeypatch.setattr(regime_module, "load_config", lambda: {"cache_root": tmp_path})
    monkeypatch.setattr(regime_module, "operational_input_blockers", lambda: {})
    run_id = "20261015T012200_verified"

    def run_partial(_config, _as_of, *, kind):
        assert kind == "provisional"
        _write_json(tmp_path / "latest.json", {"run_id": run_id})
        _write_json(tmp_path / "last_regime.json", {"run_id": run_id})
        _write_json(tmp_path / "runs" / run_id / "regime" / "summary.json", {
            "status": "ok", "run_id": run_id,
            "effective_date": "2026-10-14", "requested_as_of": "2026-10-15",
            "recorded_at": "2026-10-15T01:22:00+00:00",
            "baseline_id": "macro_regime_v2_2026-09-23",
            "baseline_verified": True, "training_unchanged": True,
            "calibration_rows": 194,
            "latest": {"Final_Regime": "High_Inflation_Slowdown"},
        })
        return 1  # A separate, non-model Yahoo auxiliary source failed.

    monkeypatch.setattr(regime_module, "refresh", run_partial)
    payload = regime_module.refresh_operational_regime(store)
    assert payload["refresh_status"] == "SUCCESS_MODEL_PARTIAL_COLLECTOR"
    assert payload["collection_status"] == "PARTIAL_AUXILIARY_SOURCES"
    assert payload["operational_mode"] == "VALIDATED_OPERATIONAL_EXTENSION"
    assert payload["calibration_sample_unchanged"] is True

    monkeypatch.setattr(
        "services.runtime.update_manager.refresh_operational_regime",
        lambda _store: payload,
    )
    result = UpdateManager(store).update_regime()
    assert result["status"] == "PARTIAL_SUCCESS"
    record_job_result(store, "regime", datetime.now(timezone.utc).isoformat(), result)
    assert store.read("health", "JOB_regime")["latest_status"] == "PARTIAL_SUCCESS"


def test_failed_new_regime_retains_prior_last_good(tmp_path, monkeypatch):
    from services.runtime import regime as regime_module

    monkeypatch.setattr(regime_module, "load_config", lambda: {"cache_root": tmp_path})
    monkeypatch.setattr(regime_module, "operational_input_blockers", lambda: {})
    old_id = "20261014T012200_old"
    new_id = "20261015T012200_failed"
    _write_json(tmp_path / "last_regime.json", {"run_id": old_id})
    _write_json(tmp_path / "runs" / old_id / "regime" / "summary.json", {
        "status": "ok", "run_id": old_id, "recorded_at": "2026-10-14T01:22:00+00:00",
        "effective_date": "2026-10-13", "baseline_verified": True,
        "training_unchanged": True, "latest": {"Final_Regime": "Reflation_Recovery"},
    })

    def failed_run(_config, _as_of, *, kind):
        _write_json(tmp_path / "latest.json", {"run_id": new_id})
        return 1

    monkeypatch.setattr(regime_module, "refresh", failed_run)
    payload = regime_module.refresh_operational_regime()
    assert payload["refresh_status"] == "RETAINED_LAST_GOOD_AFTER_PARTIAL_REFRESH"
    assert payload["freshness_status"] == "STALE"
    assert payload["effective_date"] == "2026-10-13"
