"""Credential-free 1-axis reduced macro tests: no trading routes, no web access."""
from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timedelta, timezone

import httpx

from services.api.app import app
from services.integration.live_analysis import operational_regime_overlay
from services.runtime.reduced_macro import DATASET_ID, reduced_macro_context
from services.runtime.store import RuntimeStateStore
from services.runtime.update_manager import UpdateManager


NOW = datetime(2026, 10, 15, 12, tzinfo=timezone.utc)


def _monthly_history():
    rows = []
    for n in range(16):
        serial = (2025 * 12 + 7) + n  # July 2025 to October 2026
        year, month_zero = divmod(serial - 1, 12)
        rows.append({
            "observation_date": date(year, month_zero + 1, 1).isoformat(),
            "value": 100 + n * 0.3 + n * n * 0.03,
        })
    # October release not yet available for monthly CPI/PCE on October 15.
    return rows[:-1]


def _record(store, key, values, *, stamp=NOW, role="CURRENT_OPERATIONAL_OFFICIAL"):
    store.write("fred", key, {
        "dataset_id": key,
        "source_role": role,
        "last_successful_update": stamp.isoformat(),
        "observations": [
            {"observation_date": day, "value": v} for day, v in values
        ],
    })


def _seed(store):
    _record(store, "GDPC1", [
        ("2026-04-01", 102), ("2026-07-01", 104)
    ])
    _record(store, "UNRATE", [
        ("2026-08-01", 4.5), ("2026-09-01", 4.4)
    ])
    history = [(row["observation_date"], row["value"]) for row in _monthly_history()]
    _record(store, "CPILFENS", history)
    _record(store, "PCEPILFE", history)
    _record(store, "DGS10", [
        ("2026-10-05", 4.0), ("2026-10-06", 4.01),
        ("2026-10-07", 4.02), ("2026-10-08", 4.04),
        ("2026-10-09", 4.05), ("2026-10-12", 4.06),
    ])
    _record(store, "DFII10", [
        ("2026-10-05", 1.5), ("2026-10-06", 1.51),
        ("2026-10-07", 1.52), ("2026-10-08", 1.54),
        ("2026-10-09", 1.55), ("2026-10-12", 1.57),
    ])
    _record(store, "BAMLH0A0HYM2", [
        ("2026-10-05", 3.3), ("2026-10-06", 3.31),
        ("2026-10-07", 3.32), ("2026-10-08", 3.34),
        ("2026-10-09", 3.35), ("2026-10-12", 3.37),
    ])


def test_reduced_macro_classifies_with_missing_move_ism_and_two_missing_fred(tmp_path):
    store = RuntimeStateStore(tmp_path)
    _seed(store)
    # No MOVE, ISM, ICSA or T10YIE is supplied.
    result = reduced_macro_context(store=store, now=NOW)
    assert result["status"] == "REDUCED_DESCRIPTIVE_AVAILABLE"
    assert result["freshness_label_ko"] == "현재 FRED 관측 기반 · 설명 분석"
    assert result["refit_performed"] is False
    assert result["source_mode"] == "REDUCED_FEATURE_MACRO_CONTEXT_V1"
    assert result["family_coverage"]["growth"]["usable_count"] == 2
    assert result["family_coverage"]["inflation"]["usable_count"] == 2
    assert result["family_coverage"]["financial_tightness"]["usable_count"] == 3
    assert result["final_regime"] == "Overheating_Late_Expansion"
    assert result["risk_overlay"] == "Risk_Off"
    assert result["confidence"] is None
    assert result["forecast_probability"] is None
    assert result["trade_signal"] is None
    assert result["execution_permitted"] is False
    assert result["evaluation_status"] == "NOT_BACKTESTED_OR_PIT_VALIDATED"
    assert result["frozen_model_mutated"] is False


def test_reduced_macro_has_no_regime_when_inflation_coverage_inadequate(tmp_path):
    store = RuntimeStateStore(tmp_path)
    _seed(store)
    stored = store.read("fred", "CPILFENS")
    stored["last_successful_update"] = (NOW - timedelta(days=5)).isoformat()
    store.write("fred", "CPILFENS", stored)
    result = reduced_macro_context(store=store, now=NOW)
    assert result["family_coverage"]["inflation"]["usable_count"] == 1
    assert result["status"] == "INSUFFICIENT_CURRENT_INPUTS"
    assert result["final_regime"] == "INSUFFICIENT_CURRENT_INPUTS"
    assert result["freshness_status"] == "UNAVAILABLE"
    assert result["freshness_label_ko"] == "입력자료 부족 · 분석 보류"
    assert result["execution_permitted"] is False


def test_reduced_macro_does_not_use_future_or_discontinuous_yoy_months(tmp_path):
    store = RuntimeStateStore(tmp_path)
    _seed(store)
    # Synthetic future release must never leak back into today's analysis.
    stored = store.read("fred", "CPILFENS")
    stored["observations"].append({"observation_date": "2027-01-01", "value": 10000})
    store.write("fred", "CPILFENS", stored)
    result = reduced_macro_context(store=store, now=NOW)
    cpi = next(x for x in result["input_audit"] if x["dataset_id"] == "CPILFENS")
    assert cpi["observed_at"] == "2026-09-01"
    assert cpi["vote"] == 1

    stored["observations"] = [
        x for x in stored["observations"] if x["observation_date"] != "2025-08-01"
    ]
    store.write("fred", "CPILFENS", stored)
    result = reduced_macro_context(store=store, now=NOW)
    cpi = next(x for x in result["input_audit"] if x["dataset_id"] == "CPILFENS")
    # Previous-year monthly comparison must not shift to a different month.
    assert cpi["state"] == "INSUFFICIENT_YOY_HISTORY"
    assert result["final_regime"] == "INSUFFICIENT_CURRENT_INPUTS"


def test_reduced_macro_fails_closed_on_stale_or_unauthorized_fred_role(tmp_path):
    store = RuntimeStateStore(tmp_path)
    _seed(store)
    gdp = store.read("fred", "GDPC1")
    gdp["source_role"] = "FROZEN_TRACKED_RESEARCH"
    store.write("fred", "GDPC1", gdp)
    current = reduced_macro_context(store=store, now=NOW)
    assert current["status"] == "INSUFFICIENT_CURRENT_INPUTS"
    assert current["family_coverage"]["growth"]["usable_count"] == 1


def test_reduced_macro_runtime_prefers_fresh_validated_and_reduces_stale(tmp_path, monkeypatch):
    store = RuntimeStateStore(tmp_path)
    _seed(store)
    monkeypatch.setenv("DASHBOARD_PROVIDER_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(
        "services.runtime.regime.operational_input_blockers", lambda: {}
    )
    validated = {
        "final_regime": "Disinflationary_Expansion",
        "source_mode": "FROZEN_V2_OPERATIONAL_EXTENSION",
        "freshness_status": "CURRENT_SCHEDULED",
        "refresh_status": "SUCCESS",
        "recorded_at": NOW.isoformat(),
        "effective_date": NOW.date().isoformat(),
        "refit_performed": False,
    }
    monkeypatch.setattr(
        "services.runtime.regime.latest_operational_regime",
        lambda: validated,
    )
    # Use an injected clock for the candidate and the actual clock for 'now'.
    actual_now = datetime.now(timezone.utc)
    for key in ("GDPC1", "UNRATE", "CPILFENS", "PCEPILFE", "DGS10", "DFII10", "BAMLH0A0HYM2"):
        r = store.read("fred", key)
        r["last_successful_update"] = actual_now.isoformat()
        store.write("fred", key, r)
    # A stale validated snapshot should not dominate a sufficiently covered
    # reduced context when some official sources are unavailable.
    result = operational_regime_overlay()
    assert result["source_mode"] == "REDUCED_FEATURE_MACRO_CONTEXT_V1"
    assert result["fallback_reason"] == "VALIDATED_OPERATIONAL_REGIME_STALE"
    assert result["last_validated_reference"]["status"] == "HISTORICAL_REFERENCE_ONLY"


def test_reduced_macro_recomputed_when_fred_batch_refreshes(tmp_path, monkeypatch):
    store = RuntimeStateStore(tmp_path)
    def fake_fetch(_self, symbol, limit=5000):
        return {
            "source_role": "CURRENT_OPERATIONAL_OFFICIAL",
            "observations": [
                {"observation_date": "2026-10-12", "value": 4.0},
                {"observation_date": "2026-10-13", "value": 4.1},
            ],
            "last_successful_update": datetime.now(timezone.utc).isoformat(),
        }
    monkeypatch.setattr("services.runtime.update_manager.FREDAdapter.fetch", fake_fetch)
    results = UpdateManager(store).update_fred(["DGS10"])
    assert results[0]["status"] == "SUCCESS"
    derived = store.read("regime", DATASET_ID)
    assert derived["model_id"] == "reduced_macro_descriptive_v1"
    assert derived["status"] == "INSUFFICIENT_CURRENT_INPUTS"
    assert derived["execution_permitted"] is False


def test_reduced_macro_read_only_api_on_empty_runtime_store(tmp_path, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PROVIDER_STATE_DIR", str(tmp_path))
    async def call():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.get("/api/v1/macro/reduced-regime")
    response = asyncio.run(call())
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "INSUFFICIENT_CURRENT_INPUTS"
    assert payload["trade_signal"] is None
    assert payload["execution_permitted"] is False
    assert "api_key" not in json.dumps(payload).lower()
