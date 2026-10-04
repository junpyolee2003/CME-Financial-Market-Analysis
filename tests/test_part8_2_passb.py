"""Focused Pass B product/runtime checks; never run research pipelines."""

from __future__ import annotations

import json
import asyncio
import hashlib
from pathlib import Path

import pytest
import httpx

from services.api.app import app
from services.calendar.taxonomy import TAXONOMY
from services.calendar.future import taxonomy_coverage
from services.runtime.notifications import channel_statuses, send_windows
from services.runtime.user_data import UserDataStore


ROOT = Path(__file__).resolve().parents[1]


def request(method: str, path: str, payload=None):
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.request(method, path, json=payload)

    return asyncio.run(run())


def test_user_data_store_is_atomic_allowlisted_and_secret_safe(tmp_path):
    store = UserDataStore(tmp_path)
    target = store.write("portfolio", {"positions": [], "source_role": "USER_INPUT"})
    assert target == tmp_path / "portfolio.json"
    assert store.read("portfolio")["source_role"] == "USER_INPUT"
    assert not list(tmp_path.glob("*.tmp"))
    with pytest.raises(ValueError, match="SECRET_LIKE"):
        store.write("preferences", {"api_key": "forbidden"})
    with pytest.raises(ValueError, match="UNSUPPORTED"):
        store.write("research", {})
    assert store.delete("portfolio") is True
    assert store.delete("portfolio") is False


def test_user_state_api_is_local_and_never_research_input(tmp_path, monkeypatch):
    monkeypatch.setenv("DASHBOARD_USER_DATA_DIR", str(tmp_path))
    saved = request(
        "POST",
        "/api/v1/user-state/journal",
        {"entries": [], "source_role": "USER_TRADE_JOURNAL"},
    )
    assert saved.status_code == 200
    assert saved.json()["research_model_input"] is False
    loaded = request("GET", "/api/v1/user-state/journal").json()
    assert loaded["payload"]["entries"] == []
    assert loaded["source_role"] == "LOCAL_USER_DATA_NOT_RESEARCH_INPUT"
    assert request("POST", "/api/v1/user-state/research", {}).status_code == 422


def test_notification_adapters_degrade_locally_without_external_send(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_FROM", raising=False)
    statuses = {item.channel: item for item in channel_statuses()}
    assert statuses["IN_APP"].configured is True
    assert statuses["TELEGRAM"].enabled_by_default is False
    assert statuses["EMAIL"].external_send_performed is False
    outcome = send_windows("fixture", "fixture")
    assert set(outcome) == {"sent", "status"}


def test_pass_a_taxonomy_and_unavailable_coverage_are_retained():
    # Taxonomy may expand, but previously agreed event types must never disappear.
    assert len(TAXONOMY) >= 106
    required = {
        "OPEC_MEETING",
        "OPEC_PLUS_MEETING",
        "US_ELECTION",
        "LEGISLATIVE_VOTE",
        "SHUTDOWN_DEADLINE",
        "DEBT_CEILING_DEADLINE",
        "TARIFF_EFFECTIVE",
        "SANCTION_EFFECTIVE",
        "EXECUTIVE_EFFECTIVE",
        "REGULATORY_EFFECTIVE",
        "CEASEFIRE",
        "SUPPLY_DISRUPTION",
    }
    assert required <= set(TAXONOMY)
    coverage = {
        row["event_subtype"]: row for row in taxonomy_coverage([], [])
    }
    assert set(coverage) == set(TAXONOMY)
    assert all(row["coverage_status"] for row in coverage.values())


def test_passb_runtime_paths_are_ignored_and_setup_preserves_user_data():
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    setup = (ROOT / "setup.ps1").read_text(encoding="utf-8-sig")
    assert "data/runtime/" in ignore
    assert "data\\runtime\\user-data" in setup
    assert "Remove-Item" not in "\n".join(
        line for line in setup.splitlines() if "user-data" in line
    )


def test_passb_sources_do_not_invoke_training_or_research_runners():
    changed_runtime = "\n".join(
        (ROOT / path).read_text(encoding="utf-8")
        for path in [
            "services/runtime/user_data.py",
            "services/runtime/notifications.py",
            "terminal/lib/preferences.ts",
            "terminal/lib/workstation.ts",
        ]
    ).lower()
    assert "model.fit(" not in changed_runtime
    assert "part6" not in changed_runtime
    assert "part7" not in changed_runtime


def test_status_and_contract_sources_are_json_serializable():
    statuses = [item.__dict__ for item in channel_statuses()]
    assert json.loads(json.dumps(statuses))[0]["channel"] == "IN_APP"


def test_passb_artifacts_are_complete_and_hash_locked():
    directory = ROOT / "analysis/integration/part8_2"
    required = {
        "passb_handoff.json",
        "passb_manifest.json",
        "feature_acceptance.json",
        "user_state_contract.json",
        "alert_contract.json",
        "portfolio_contract.json",
        "journal_contract.json",
        "export_report_contract.json",
        "final_runtime_dependency_audit.json",
    }
    assert required == {path.name for path in directory.glob("*.json")}
    manifest = json.loads((directory / "passb_manifest.json").read_text())
    for relative, expected in manifest["artifact_hashes"].items():
        assert hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == expected
    assert manifest["2026_outcomes_used"] is False
    assert manifest["model_fitting_performed"] is False
    assert manifest["part6_runner_invoked"] is False
    assert manifest["part7_runner_invoked"] is False
