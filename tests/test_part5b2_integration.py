import asyncio
import json
import subprocess
from datetime import datetime
from pathlib import Path

import httpx

from services.api.app import app
from services.api.assets import DRIVERS,PROVENANCE,asset_state
from services.api.contracts import FreshnessStatus
from services.api.providers import _observation
from services.calendar.service import calendar_payload,event_payload
from services.integration.technical import technical_state
from services.runtime.providers import CFTCAdapter,EIAAdapter,EIASeries,FREDAdapter
from services.runtime.scheduler import SCHEDULES
from services.runtime.sec import CURRENT_PROXY_CIKS
from services.runtime.store import RuntimeStateStore
from services.runtime.update_manager import automated_dataset_ids

ROOT=Path(__file__).resolve().parents[1]
BASE="67b4ac7568fc71e956860176debfa8e85cb5b4cd"


def get(path):
    async def request():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client: return await client.get(path)
    return asyncio.run(request())


def test_all_five_asset_states_and_driver_profiles():
    assert set(DRIVERS)=={"NQ","GC","SI","CL","NG"}
    for asset in DRIVERS:
        state=asset_state(asset)
        assert state and state.asset_id==asset
        assert state.current_state.historical_or_current=="UNAVAILABLE"
        assert state.current_state.payload is None
        assert state.historical_evidence.historical_or_current=="HISTORICAL_RESEARCH_EVIDENCE"
        assert state.scenario_inputs.status=="READY_AUTOMATIC_ORDINAL_CONTEXT"
        assert state.scenario_inputs.payload["operational"]["numeric_probability"] is None
        assert len(state.monthly_outlook.payload["selected_component_by_target"]) == 7
        assert state.strategy.payload["trade_action"] is None


def test_team_branch_provenance_is_explicit():
    assert {p["source_branch"] for p in PROVENANCE.values()}=={"NASDAQ100","gold","silver","analysis/wti-first-pass","NG-Analysis"}
    assert all(len(p["source_commit"])==40 and p["source_file"] and p["reuse_decision"] and p["port_status"] for p in PROVENANCE.values())


def test_fred_normalization_and_atomic_runtime_write(tmp_path):
    raw={"observations":[{"date":"2026-09-01","value":".","realtime_start":"2026-09-02"},{"date":"2026-09-02","value":"4.25","realtime_start":"2026-09-03"}]}
    payload=FREDAdapter.normalize("DFF",raw,"2026-10-03T00:00:00+00:00")
    assert payload["latest_observation_date"]=="2026-09-02" and payload["observations"][0]["value"]==4.25
    store=RuntimeStateStore(tmp_path); path=store.write("fred","DFF",payload)
    assert path.exists() and not list(path.parent.glob("*.tmp")) and store.read("fred","DFF")==payload


def test_eia_normalization_preserves_period_not_fake_release_time(tmp_path):
    spec=EIASeries("NG_STORAGE","NG","natural-gas/stor/wkly","x","weekly",86400,"저장","BCF")
    raw={"response":{"data":[{"period":"2026-09-25","value":"3500","unit":"BCF"}]}}
    payload=EIAAdapter.normalize(spec,raw,"2026-10-03T00:00:00+00:00")
    assert payload["latest_observation_period"]=="2026-09-25"
    assert payload["release_time_status"]=="PROVIDER_RETRIEVAL_TIME_ONLY"
    RuntimeStateStore(tmp_path).write("eia","NG_STORAGE",payload)


def test_cftc_mapping_and_nq_ambiguity_stays_secondary():
    rows=[{"report_date_as_yyyy_mm_dd":"2026-09-29","noncomm_positions_long_all":"100","noncomm_positions_short_all":"80","open_interest_all":"1000"}]
    nq=CFTCAdapter.normalize("NQ",rows,"2026-10-03T00:00:00+00:00")
    assert nq["records"][0]["category"]=="LEGACY_OR_TFF_SECONDARY_CONTEXT_ONLY"
    assert nq["records"][0]["net"]==20


def test_sec_current_proxy_is_not_historical_membership():
    assert CURRENT_PROXY_CIKS["AAPL"]=="0000320193"
    source=(ROOT/"services/runtime/sec.py").read_text()
    assert "CURRENT_PROXY_UNIVERSE_NOT_HISTORICAL_MEMBERSHIP" in source


def test_scheduler_cadence_and_auto_update_kpi():
    assert SCHEDULES["fred"].interval_seconds>=21600
    assert SCHEDULES["eia"].interval_seconds>=86400
    assert SCHEDULES["cftc"].interval_seconds>=86400
    assert SCHEDULES["sec"].interval_seconds>=86400
    assert len(automated_dataset_ids())==49


def test_failed_or_stale_provider_is_never_fresh():
    assert _observation([],2)==(None,FreshnessStatus.UNAVAILABLE)
    old=[{"last_successful_update":"2020-01-01T00:00:00+00:00"}]
    assert _observation(old,2)[1] is FreshnessStatus.STALE


def test_common_technical_engine_all_assets_is_auxiliary_not_executable():
    for asset in ["NQ","GC","SI","CL","NG"]:
        payload=technical_state(asset)
        assert payload["asset"]==asset and payload["valid_for_actual_contract_execution"] is False
        assert payload["historical_or_current"]=="UNAVAILABLE"
        assert payload["frozen_research_view_available"] is True
        assert payload["indicators"]=={}
        assert payload["frozen_research_dataset_id"]==f"{asset}_CONTINUOUS_RESEARCH"


def test_curve_and_options_governance():
    for asset in ["NQ","GC","SI","CL","NG"]:
        state=asset_state(asset)
        assert state.curve.status=="PROVIDER_REQUIRED" and "연속선물" in state.curve.limitations[0]
        assert state.options.status=="ENTITLEMENT_REQUIRED"
        assert state.options.payload["identity"]==f"{asset} futures options"
        assert state.options.payload["etf_substitution_allowed"] is False


def test_cross_asset_current_and_history_are_separate():
    state=asset_state("GC")
    assert state.cross_asset.payload["status"]=="NO_AUTOMATIC_MARKET_CONTEXT"
    assert state.cross_asset.payload["metrics"]==[]
    assert state.cross_asset.historical_or_current=="HISTORICAL_RESEARCH_EVIDENCE"
    assert "인과관계" in state.cross_asset.limitations[0]


def test_calendar_null_consensus_kst_and_routing():
    payload=calendar_payload()
    assert payload["source_count"]>=1 and payload["future_schedule_status"]=="AUTO_REFRESH_WITH_EXPLICIT_COVERAGE_STATUS"
    event=next(e for e in payload["events"] if e["scheduled_time_kst"])
    assert event["consensus"] is None and event["scheduled_time_kst"].endswith("+09:00")
    assert event_payload(event["event_id"])["event_id"]==event["event_id"]
    assert event["affected_assets"]


def test_api_semantic_endpoints_and_chart_truthfulness():
    for asset in ["NQ","GC","SI","CL","NG"]:
        assert get(f"/api/v1/assets/{asset}/state").status_code==200
        technical=get(f"/api/v1/assets/{asset}/technical").json()
        assert technical["source_role"]=="AUXILIARY_CONTINUOUS_MARKET_CONTEXT"
        assert technical["status"]=="AUTOMATIC_MARKET_CONTEXT_UNAVAILABLE"
    chart=get("/api/v1/charts/NQ_CONTINUOUS_RESEARCH?interval=1D").json()
    assert chart["data_type"]=="OHLC" and chart["actual_contract"] is False and chart["live_label_allowed"] is False
    assert get("/api/v1/calendar").json()["consensus_provider_status"]=="NOT_CONFIGURED_CONSENSUS_NULL"


def test_frozen_nq_paths_unchanged_and_no_production_fabrication():
    paths=["analysis/nq","src/nq","config/nq_backtest_v1.yaml","config/nq_events_v1.yaml","config/nq_features_v1.yaml","config/nq_live_sources_v1.yaml","config/nq_part1_v1.yaml","config/nq_part2_v1.yaml","config/nq_part3_v1.yaml","config/nq_part4_v1.yaml"]
    changed=subprocess.run(["git","diff","--name-only",BASE,"--",*paths],cwd=ROOT,check=True,capture_output=True,text=True).stdout.strip()
    assert not changed
    sources=[ROOT/"services",ROOT/"terminal/components",ROOT/"terminal/lib"]
    text="\n".join(path.read_text(encoding="utf-8") for root in sources for path in root.rglob("*") if path.is_file() and path.suffix in {".py",".ts",".tsx"} and "node_modules" not in path.parts)
    assert "Math.random(" not in text and "MockMarketDataProvider" not in text
    assert not any(token in text for token in ["C:\\Users\\junpy","C:\\Users\\a1shi"])


def test_part5b2_handoff_and_manifest_are_reproducible():
    out=ROOT/"analysis/integration/part5b2"
    required={"asset_component_matrix.csv","asset_driver_registry.csv","integration_provenance.csv","provider_implementation_status.csv","auto_update_status.csv","current_data_coverage.csv","historical_evidence_registry.csv","technical_integration_status.csv","curve_positioning_status.csv","options_integration_status.csv","cross_asset_integration_status.csv","calendar_source_registry.csv","calendar_component_status.csv","frontend_component_status.csv","api_endpoint_inventory.csv","part5b2_handoff.json","part5b2_manifest.json"}
    assert required<={path.name for path in out.iterdir()}
    handoff=json.loads((out/"part5b2_handoff.json").read_text())
    assert handoff["auto_update_capable_count_before"]==0 and handoff["auto_update_capable_count_after"]==44
    assert handoff["hook_only_count_before"]==38 and handoff["hook_only_count_after"]==10
    assert handoff["frozen_nq_modified"] is False
    assert handoff["numeric_scenario_probabilities_generated"] is False
    assert handoff["monthly_expected_values_generated"] is False
    assert handoff["trade_recommendations_generated"] is False
    assert handoff["personal_path_violations"]==handoff["embedded_secret_violations"]==handoff["mock_market_violations"]==0
    manifest=json.loads((out/"part5b2_manifest.json").read_text())
    forbidden=("__pycache__",".pyc","node_modules",".next","data/runtime","data/cache","session")
    for source in manifest["implementation_sources"]:
        path=source["path"]
        assert not any(token in path.lower() for token in forbidden)
        assert subprocess.run(["git","ls-files","--error-unmatch",path],cwd=ROOT,capture_output=True).returncode==0
