"""Final product/runtime polish contracts. No research or model runner is invoked."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx

from services.api.app import app
from services.calendar.sources import parse_bea, parse_fomc, parse_g17, parse_ism


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/calendar"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def request(method: str, path: str, payload=None):
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.request(method, path, json=payload)

    return asyncio.run(run())


def test_current_fomc_markup_keeps_two_day_meetings_date_only():
    rows = parse_fomc(fixture("fomc_current.html"))
    meetings = [r for r in rows if r["event_subtype"] == "FOMC_MEETING"]
    assert [r["scheduled_date"] for r in meetings] == [
        "2026-10-27",
        "2026-10-28",
        "2026-12-08",
        "2026-12-09",
    ]
    assert all(r["scheduled_at"] is None for r in meetings)
    assert all(r["verification_status"] == "DATE_ONLY_VERIFIED" for r in meetings)
    assert any(r["event_subtype"] == "FOMC_MINUTES" for r in rows)


def test_bea_current_schedule_maps_only_existing_gdp_and_pce_subtypes():
    rows = parse_bea(fixture("bea_schedule.html"))
    assert {(r["event_subtype"], r["scheduled_date"]) for r in rows} == {
        ("GDPC1", "2026-10-29"),
        ("PCEPI", "2026-10-29"),
    }
    assert all(r["scheduled_at"].endswith("-04:00") for r in rows)
    assert all(r["scheduled_time_kst"].startswith("2026-10-29T21:30") for r in rows)


def test_g17_official_release_dates_and_explicit_time():
    rows = parse_g17(fixture("g17_feed.html"))
    future = [r for r in rows if r["scheduled_date"] >= "2026-10-03"]
    assert [r["scheduled_date"] for r in future] == [
        "2026-10-16",
        "2026-11-17",
        "2026-12-16",
    ]
    assert all(
        r["event_subtype"] == "INDPRO"
        and r["source_timezone"] == "America/New_York"
        and r["scheduled_at"][11:16] == "09:15"
        for r in future
    )


def test_ism_dedicated_calendar_maps_manufacturing_and_services():
    rows = parse_ism(fixture("ism_release_calendar.html"))
    mapped = {(r["event_subtype"], r["scheduled_date"]) for r in rows}
    assert {
        ("ISM_MANUFACTURING", "2026-10-01"),
        ("ISM_SERVICES", "2026-10-05"),
        ("ISM_MANUFACTURING", "2026-11-02"),
        ("ISM_SERVICES", "2026-11-04"),
        ("ISM_MANUFACTURING", "2026-12-01"),
        ("ISM_SERVICES", "2026-12-03"),
    } <= mapped
    assert {r["event_subtype"] for r in rows} <= {"ISM_MANUFACTURING", "ISM_SERVICES"}
    assert all(r["scheduled_at"] and r["scheduled_at"][11:16] == "10:00" for r in rows)
    assert not any("Forecast" in r["title_ko"] for r in rows)


def test_windows_notification_requires_explicit_opt_in_and_degrades_safely():
    denied = request(
        "POST",
        "/api/v1/notifications/windows",
        {"enabled": False, "title": "fixture", "message": "fixture"},
    )
    assert denied.status_code == 422
    accepted = request(
        "POST",
        "/api/v1/notifications/windows",
        {"enabled": True, "title": "fixture", "message": "fixture"},
    )
    assert accepted.status_code == 200
    assert set(accepted.json()) == {"sent", "status"}


def test_polish_source_contracts_preserve_frozen_research_boundaries():
    combined = "\n".join(
        (ROOT / path).read_text(encoding="utf-8")
        for path in [
            "services/calendar/sources.py",
            "services/calendar/future.py",
            "services/runtime/notifications.py",
            "terminal/lib/workstation.ts",
        ]
    ).lower()
    assert "model.fit(" not in combined
    assert "t00:00:00z" not in (ROOT / "terminal/lib/workstation.ts").read_text()


def test_final_polish_artifacts_and_governance_flags():
    directory = ROOT / "analysis/integration/part8_3"
    required = {
        "final_polish_manifest.json",
        "calendar_local_acceptance_contract.json",
        "calendar_source_fix_audit.json",
        "alert_runtime_fix_contract.json",
        "windows_notification_contract.json",
        "ui_final_acceptance.json",
        "dependency_security_audit.json",
        "final_competition_readiness.json",
    }
    assert required == {path.name for path in directory.glob("*.json")}
    import json

    manifest = json.loads((directory / "final_polish_manifest.json").read_text())
    assert manifest["frozen_research_change_count"] == 0
    assert manifest["frozen_hash_expected_count"] == 45
    assert manifest["2026_outcomes_used"] is False
    assert manifest["model_fitting_performed"] is False
