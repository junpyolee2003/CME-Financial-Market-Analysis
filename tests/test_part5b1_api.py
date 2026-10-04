import json
import re
import asyncio
from pathlib import Path

import httpx

from services.api.app import app
from services.api.contracts import FreshnessStatus, ProviderHealth
from services.api.freshness import label_ko
from services.api.macro import REGIME_PATH
from services.api.providers import provider_registry
from services.api.registry import ASSETS, asset_chart_registry, macro_chart_registry

ROOT=Path(__file__).resolve().parents[1]


def get(path):
    async def request():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
            return await client.get(path)
    return asyncio.run(request())


def test_health_and_provider_failure_are_module_scoped(monkeypatch):
    monkeypatch.delenv("FRED_API_KEY",raising=False)
    assert get("/api/v1/health").status_code==200
    status=get("/api/v1/system/status").json()
    assert status["application_available"] is True
    assert status["module_scoped_degradation"] is True
    assert status["market"]["mock_market_data"] is False


def test_asset_registry_and_micro_mapping():
    mapping={a.asset_id:a.micro_symbol for a in ASSETS}
    assert mapping=={"NQ":"MNQ","GC":"MGC","SI":"SIL","CL":"MCL","NG":"MNG"}
    assert {a["asset_id"] for a in get("/api/v1/assets").json()["assets"]}==set(mapping)


def test_provider_health_serialization_and_freshness_translation():
    item=ProviderHealth(provider_id="x",provider_name="X",category="TEST",configured=False,authenticated=None,entitled=None,connection_status="NOT_CONFIGURED",freshness_status=FreshnessStatus.UNAVAILABLE,degraded_mode=True,affected_components=["x"])
    assert item.model_dump(mode="json")["freshness_status"]=="UNAVAILABLE"
    assert label_ko(FreshnessStatus.ENTITLEMENT_REQUIRED)=="권한 필요"


def test_configured_but_unprobed_providers_are_not_claimed_fresh(monkeypatch):
    monkeypatch.setenv("FRED_API_KEY","configured-secret-not-read")
    monkeypatch.setenv("EIA_API_KEY","configured-secret-not-read")
    monkeypatch.setenv("TELEGRAM_API_ID","configured-secret-not-read")
    monkeypatch.setenv("TELEGRAM_API_HASH","configured-secret-not-read")
    monkeypatch.setattr("services.api.providers.RuntimeStateStore.list_provider",lambda self,provider:[])
    providers={provider.provider_id:provider for provider in provider_registry()}
    for provider_id in ["fred","eia","telegram"]:
        provider=providers[provider_id]
        assert provider.configured is True
        assert provider.connection_status.startswith("CONFIGURED_NOT_")
        assert provider.freshness_status is FreshnessStatus.UNAVAILABLE


def test_macro_regime_is_read_only_and_never_refit():
    before=REGIME_PATH.read_bytes()
    payload=get("/api/v1/macro/regime").json()
    assert payload["refit_performed"] is False
    assert payload["source_mode"]=="FROZEN_RECONSTRUCTED_BASELINE"
    assert len(payload["history"])>=9
    assert REGIME_PATH.read_bytes()==before


def test_macro_registry_and_chart_truthfulness():
    series=get("/api/v1/macro/series").json()["series"]
    assert len(series)>=35
    assert all(s["chart_type"]=="LINE" for s in series)
    assert all(s["intraday_available"] is False for s in series)
    charts=macro_chart_registry()
    assert all("CANDLE" not in c.chart_types_supported for c in charts)
    assert all(c.AUTO_UPDATE_CAPABLE is (c.provider_id=="fred" or c.dataset_id=="DXY") for c in charts)
    dxy=next(c for c in charts if c.dataset_id=="DXY")
    es=next(c for c in charts if c.dataset_id=="ES_AUX")
    hg=next(c for c in charts if c.dataset_id=="HG_AUX")
    assert dxy.automatic_update_status=="IMPLEMENTED"
    assert es.automatic_update_status=="FROZEN_RESEARCH_ONLY"
    assert hg.automatic_update_status=="FROZEN_RESEARCH_ONLY"
    assert all(c.AUTO_UPDATE_CAPABLE is c.dataset_id.endswith("_AUTO_AUX") for c in asset_chart_registry())
    assert all(c.automatic_update_status in {"IMPLEMENTED","HOOK_READY_NOT_IMPLEMENTED","NOT_IMPLEMENTED","FROZEN_RESEARCH_ONLY","FROZEN_RESEARCH_FALLBACK"} for c in charts+asset_chart_registry())
    asset_charts=get("/api/v1/charts/registry").json()["datasets"]
    nq=next(x for x in asset_charts if x["dataset_id"]=="NQ_CONTINUOUS_RESEARCH")
    assert nq["chart_types_supported"]==["CANDLE","LINE"]
    assert nq["available_intervals"]==["1D","1W"]


def test_options_identity_and_empty_state_for_all_assets():
    for asset in ["NQ","GC","SI","CL","NG"]:
        payload=get(f"/api/v1/assets/{asset}").json()
        assert payload["options"]["identity"]==f"{asset} futures options"
        assert payload["options"]["current_chain"]=="ENTITLEMENT_REQUIRED"
        assert payload["options"]["etf_substitution_allowed"] is False


def test_current_and_historical_are_never_mixed():
    nq=get("/api/v1/assets/NQ").json()
    assert nq["current_state"]["historical_or_current"]=="UNAVAILABLE"
    assert nq["current_state"]["price"] is None
    assert nq["historical_research"]["source_role"]=="CONTINUOUS_RESEARCH_SERIES"
    assert nq["historical_research"]["live_current_claim"] is False
    assert nq["historical_research"]["snapshot_as_of"].startswith("2026-09-18")
    assert nq["historical_research"]["freshness_status"]=="STALE"
    operational=json.loads((ROOT/"analysis/nq/results/part4/pass2/technical_current_operational_status.json").read_text())
    assert operational["historical_research_snapshot_as_of"].startswith("2026-09-18")
    assert operational["live_current_claim"] is False


def test_new_production_files_have_no_personal_paths_or_secret_values():
    paths=list((ROOT/"services").rglob("*.py"))+list((ROOT/"terminal").rglob("*.ts"))+list((ROOT/"terminal").rglob("*.tsx"))+[ROOT/"setup.ps1",ROOT/"run_dashboard.ps1"]
    paths=[p for p in paths if "node_modules" not in p.parts and ".next" not in p.parts and "tests" not in p.parts]
    personal=re.compile(r"C:[/\\]Users[/\\](?:junpy|a1shi|User)",re.I)
    secret_assignment=re.compile(r"(?:FRED_API_KEY|EIA_API_KEY|TELEGRAM_API_HASH)\s*=\s*[^\s\"']+")
    for path in paths:
        text=path.read_text(encoding="utf-8")
        assert not personal.search(text),path
        assert not secret_assignment.search(text),path
