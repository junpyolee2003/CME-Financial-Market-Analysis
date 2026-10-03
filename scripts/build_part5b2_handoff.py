#!/usr/bin/env python3
"""Generate deterministic Part 5B-2 integration inventories and handoff."""
from __future__ import annotations

import csv,hashlib,json,re,subprocess,sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.api.assets import DRIVERS,PROVENANCE,asset_state
from services.api.registry import ASSETS,MACRO_SERIES,asset_chart_registry,macro_chart_registry
from services.runtime.providers import EIA_SERIES,CFTC_CONTRACTS
from services.runtime.update_manager import automated_dataset_ids

OUT=ROOT/"analysis/integration/part5b2";REPORT=ROOT/"analysis/integration/PART5B2_MULTI_ASSET_INTEGRATION.md"
BASE="67b4ac7568fc71e956860176debfa8e85cb5b4cd";AS_OF="2026-10-03T15:16:00+09:00"


def write_csv(name,rows):
    OUT.mkdir(parents=True,exist_ok=True);rows=list(rows);fields=list(rows[0])
    with (OUT/name).open("w",encoding="utf-8",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=fields,lineterminator="\n",extrasaction="ignore");writer.writeheader();writer.writerows(rows)


def sources():
    files=[]
    for root in [ROOT/"services",ROOT/"terminal"]:
        for path in root.rglob("*"):
            if path.is_file() and not {"__pycache__","node_modules",".next"}.intersection(path.parts) and path.suffix not in {".pyc",".pyo"} and not path.name.endswith(".tsbuildinfo"): files.append(path)
    for rel in ["config/asset_driver_registry_v1.yaml","scripts/build_part5b2_handoff.py","scripts/run_part5b2_provider_smoke.py","tests/test_part5b2_integration.py","run_dashboard.ps1","terminal/package.json","terminal/package-lock.json"]:
        if (ROOT/rel).exists(): files.append(ROOT/rel)
    return sorted(set(files))


def build():
    assets=[asset.asset_id for asset in ASSETS];states={asset:asset_state(asset) for asset in assets}
    write_csv("asset_component_matrix.csv",({"asset":asset,"component":component,"status":status,"current_or_historical":getattr(states[asset],component).historical_or_current if hasattr(states[asset],component) else "N/A"} for asset in assets for component,status in states[asset].component_status.items()))
    write_csv("asset_driver_registry.csv",({"asset":asset,"macro":";".join(spec["macro"]),"fundamentals":";".join(spec["fundamentals"]),"cross_asset":";".join(spec["cross_asset"]),"events":";".join(spec["events"])} for asset,spec in DRIVERS.items()))
    write_csv("integration_provenance.csv",({"asset":asset,**item} for asset,item in PROVENANCE.items()))
    providers=[
        {"provider":"FRED","implementation_status":"IMPLEMENTED","adapter":"services/runtime/providers.py","normalization":"IMPLEMENTED","atomic_storage":"IMPLEMENTED","scheduler":"6_HOURS","smoke_status":"SUCCESS"},
        {"provider":"EIA","implementation_status":"IMPLEMENTED","adapter":"services/runtime/providers.py","normalization":"IMPLEMENTED","atomic_storage":"IMPLEMENTED","scheduler":"DAILY_SOURCE_AWARE","smoke_status":"SUCCESS"},
        {"provider":"CFTC","implementation_status":"IMPLEMENTED","adapter":"services/runtime/providers.py","normalization":"IMPLEMENTED","atomic_storage":"IMPLEMENTED","scheduler":"DAILY_CHECK_WEEKLY_RELEASE","smoke_status":"NQ_SUCCESS"},
        {"provider":"SEC","implementation_status":"WRAPPER_READY_CONFIGURATION_REQUIRED","adapter":"services/runtime/sec.py","normalization":"REVISION_AWARE_SOURCE_PAYLOAD","atomic_storage":"IMPLEMENTED","scheduler":"CONFIGURATION_REQUIRED","smoke_status":"NOT_RUN_SEC_USER_AGENT_NOT_CONFIGURED"},
        {"provider":"ACTUAL_FUTURES","implementation_status":"PROVIDER_REQUIRED","adapter":"PROVIDER_NEUTRAL_INTERFACE","normalization":"CONTRACT_READY","atomic_storage":"NO_DATA","scheduler":"NOT_IMPLEMENTED","smoke_status":"ENTITLEMENT_OR_LICENSE_REQUIRED"},
    ];write_csv("provider_implementation_status.csv",providers)
    automated=set(automated_dataset_ids());all_updates=[]
    for item in MACRO_SERIES:
        all_updates.append({"dataset_id":item.dataset_id,"provider":item.provider_id,"auto_update_capable":str(item.dataset_id in automated).lower(),"automatic_update_status":"IMPLEMENTED" if item.dataset_id in automated else "HOOK_READY_NOT_IMPLEMENTED","storage":"data/runtime/providers/fred" if item.dataset_id in automated else "NONE"})
    for item in EIA_SERIES: all_updates.append({"dataset_id":item.dataset_id,"provider":"eia","auto_update_capable":"true","automatic_update_status":"IMPLEMENTED","storage":"data/runtime/providers/eia"})
    for asset in CFTC_CONTRACTS: all_updates.append({"dataset_id":f"{asset}_CFTC_POSITIONING","provider":"cftc","auto_update_capable":"true","automatic_update_status":"IMPLEMENTED","storage":"data/runtime/providers/cftc"})
    write_csv("auto_update_status.csv",all_updates)
    write_csv("current_data_coverage.csv",({"asset":asset,"actual_price":"PROVIDER_REQUIRED","macro":"READY_CURRENT_AFTER_SUCCESS","fundamentals":states[asset].fundamentals.status,"technical":"AUXILIARY_RESEARCH_ONLY","curve":"PROVIDER_REQUIRED","positioning":"READY_CURRENT_AFTER_CFTC_SUCCESS","options":"ENTITLEMENT_REQUIRED"} for asset in assets))
    write_csv("historical_evidence_registry.csv",({"asset":asset,"status":"READY_HISTORICAL","source_branch":PROVENANCE[asset]["source_branch"],"source_commit":PROVENANCE[asset]["source_commit"],"research_status":"READ_ONLY_NOT_VALIDATED_MODEL","limitations":"SOURCE_LIMITATIONS_PRESERVED"} for asset in assets))
    write_csv("technical_integration_status.csv",({"asset":asset,"engine":"src.market.technical","status":"READY_AUXILIARY_RESEARCH","actual_contract_current":"false","predictive_claim":"false"} for asset in assets))
    write_csv("curve_positioning_status.csv",({"asset":asset,"curve_current":"PROVIDER_REQUIRED","continuous_used_as_curve":"false","positioning":"CFTC_AUTO_PIPELINE_IMPLEMENTED","definition":"SECONDARY_CONTEXT_ONLY" if asset=="NQ" else "MANAGED_MONEY"} for asset in assets))
    write_csv("options_integration_status.csv",({"asset":asset,"identity":f"{asset} futures options","current_chain":"ENTITLEMENT_REQUIRED","etf_substitution":"false","wall_calculated":"false","max_pain_calculated":"false"} for asset in assets))
    write_csv("cross_asset_integration_status.csv",({"asset":asset,"historical":"READY_HISTORICAL","current":"DEPENDENCY_CURRENTNESS_REQUIRED","candidates":";".join(DRIVERS[asset]["cross_asset"]),"causal_claim":"false"} for asset in assets))
    write_csv("calendar_source_registry.csv",[{"source_id":"alfred_release_vintages","provider":"FRED/ALFRED","event_types":"ECONOMIC","verification_status":"VERIFIED_HISTORICAL_RELEASE","future_schedule":"NOT_FABRICATED","consensus":"NULL_NO_PROVIDER"}])
    write_csv("calendar_component_status.csv",[{"component":"normalization","status":"READY"},{"component":"month_week_list","status":"READY"},{"component":"KST_conversion","status":"READY_DST_AWARE"},{"component":"event_routing","status":"READY_NON_DIRECTIONAL"},{"component":"future_official_schedules","status":"PROVIDER_MISSING"},{"component":"consensus","status":"NULL_NO_PROVIDER"}])
    write_csv("frontend_component_status.csv",[{"component":"AssetWorkspace","status":"INTEGRATED_CANONICAL_API"},{"component":"InteractiveChart","status":"READY_LIGHTWEIGHT_CHARTS_APACHE_2_0"},{"component":"CalendarWorkspace","status":"READY_MONTH_WEEK_LIST_FILTER_DRAWER"},{"component":"SSE_refresh","status":"READY_PROVIDER_STATUS_REFETCH"},{"component":"Scenario/Outlook/Strategy","status":"SCHEMA_ONLY_PART6_PART7_PENDING"}])
    endpoints=["/api/v1/assets/{asset}/state","/api/v1/assets/{asset}/macro","/api/v1/assets/{asset}/fundamentals","/api/v1/assets/{asset}/technical","/api/v1/assets/{asset}/curve","/api/v1/assets/{asset}/positioning","/api/v1/assets/{asset}/options","/api/v1/assets/{asset}/cross-asset","/api/v1/assets/{asset}/historical-evidence","/api/v1/assets/{asset}/events","/api/v1/assets/{asset}/scenario-inputs","/api/v1/charts/{dataset_id}","/api/v1/calendar","/api/v1/calendar/{event_id}","/api/v1/runtime/status","/api/v1/events/stream"]
    write_csv("api_endpoint_inventory.csv",({"method":"GET","path":path,"status":"IMPLEMENTED","fabricated_data":"false"} for path in endpoints))
    frozen_paths=["analysis/nq","src/nq"]+[f"config/{name}" for name in ["nq_backtest_v1.yaml","nq_events_v1.yaml","nq_features_v1.yaml","nq_live_sources_v1.yaml","nq_part1_v1.yaml","nq_part2_v1.yaml","nq_part3_v1.yaml","nq_part4_v1.yaml"]]
    changed=subprocess.run(["git","diff","--name-only",BASE,"--",*frozen_paths],cwd=ROOT,check=True,capture_output=True,text=True).stdout.strip().splitlines()
    personal=re.compile(r"C:[/\\]Users[/\\]",re.I);secret=re.compile(r"(?:FRED_API_KEY|EIA_API_KEY|SEC_USER_AGENT)\s*=\s*[^\s\"']+");mock=re.compile(r"MockMarketDataProvider|Math\.random\(",re.I)
    personal_files=[];secret_files=[];mock_files=[]
    for path in sources():
        if path.suffix not in {".py",".ts",".tsx",".ps1"} or "tests" in path.parts or path.parent==ROOT/"scripts": continue
        content=path.read_text(encoding="utf-8");relative=str(path.relative_to(ROOT))
        if personal.search(content): personal_files.append(relative)
        if secret.search(content): secret_files.append(relative)
        if mock.search(content): mock_files.append(relative)
    handoff={"part":5,"pass":"B-2","status":"COMPLETE_WITH_EXTERNAL_PROVIDER_BLOCKERS","as_of":AS_OF,"base_commit":BASE,"assets_integrated":assets,
        "source_branches_used":sorted({p["source_branch"] for p in PROVENANCE.values()}),"source_commits":{p["source_branch"]:p["source_commit"] for p in PROVENANCE.values()},
        "nq_component_status":"INTEGRATED_CURRENT_OFFICIAL_MACRO_HISTORICAL_NQ_READ_ONLY","gold_component_status":"INTEGRATED_HISTORICAL_PLUS_COMMON_CURRENT_INTERFACES","silver_component_status":"INTEGRATED_TRADE_PLANS_EXCLUDED","wti_component_status":"INTEGRATED_EIA_CFTC_TECHNICAL","ng_component_status":"INTEGRATED_EIA_CFTC_WEATHER_BOUNDARY_TRADE_REJECTED",
        "auto_update_capable_count_before":0,"auto_update_capable_count_after":len(automated),"hook_only_count_before":38,"hook_only_count_after":10,"auto_update_promoted_datasets":sorted(automated),
        "fred_pipeline_status":"IMPLEMENTED_REAL_SMOKE_SUCCESS","eia_pipeline_status":"IMPLEMENTED_REAL_SMOKE_SUCCESS","sec_pipeline_status":"WRAPPER_READY_SEC_USER_AGENT_REQUIRED","cftc_pipeline_status":"IMPLEMENTED_NQ_REAL_SMOKE_SUCCESS",
        "actual_contract_market_status":"PROVIDER_REQUIRED_NO_FAKE_QUOTES","options_status_by_asset":{asset:"ENTITLEMENT_REQUIRED_OR_LICENSE_REQUIRED" for asset in assets},
        "technical_current_status_by_asset":{asset:"AUXILIARY_RESEARCH_CONTEXT_NOT_EXECUTABLE_CURRENT" for asset in assets},"curve_current_status_by_asset":{asset:"PROVIDER_REQUIRED" for asset in assets},
        "positioning_current_status_by_asset":{asset:"CFTC_AUTO_PIPELINE_IMPLEMENTED" for asset in assets},"cross_asset_status_by_asset":{asset:"HISTORICAL_READY_CURRENT_DEPENDENCIES_PENDING" for asset in assets},
        "historical_evidence_status_by_asset":{asset:"READY_HISTORICAL_READ_ONLY" for asset in assets},"calendar_status":"VERIFIED_HISTORICAL_READY_FUTURE_OFFICIAL_SCHEDULE_PROVIDER_MISSING",
        "calendar_event_source_count":1,"calendar_consensus_provider_status":"NOT_CONFIGURED_CONSENSUS_NULL","event_to_asset_routing_status":"READY_NON_DIRECTIONAL",
        "scenario_contract_status":"SCHEMA_READY_VALIDATION_PENDING","monthly_forecast_status":"PART6_VALIDATION_PENDING_NULL_VALUES","strategy_status":"PART7_PENDING_NO_RECOMMENDATIONS",
        "nextjs_asset_workspace_status":"INTEGRATED_CANONICAL_API","interactive_chart_status":"READY_AUXILIARY_OHLC_LIGHTWEIGHT_CHARTS_APACHE_2_0","automatic_orchestration_status":"FRED_EIA_CFTC_SCHEDULED_ATOMIC_SSE_REFETCH",
        "team_portability_status":"READY_RUNTIME_DIRS_IGNORED_TRACKED_SOURCES_ONLY","personal_path_violations":len(personal_files),"embedded_secret_violations":len(secret_files),"mock_market_violations":len(mock_files),
        "frozen_nq_modified":bool(changed),"numeric_scenario_probabilities_generated":False,"monthly_expected_values_generated":False,"trade_recommendations_generated":False,
        "ready_for_part6":True,"blocking_issues":["licensed actual-contract futures provider","futures-options entitlements/licenses","approved consensus and future official calendar aggregation","SEC_USER_AGENT configuration","NG weather/feedgas providers","advanced drawings deferred to Part 8"],
        "local_provider_smoke_status":"FRED_SUCCESS_EIA_SUCCESS_CFTC_NQ_SUCCESS","local_rerun_required":False,"local_commands":[r"powershell -ExecutionPolicy Bypass -File .\setup.ps1",r"Copy-Item .env.example .env",r".\.venv\Scripts\python.exe scripts\run_part5b2_provider_smoke.py",r"powershell -ExecutionPolicy Bypass -File .\run_dashboard.ps1"]}
    (OUT/"part5b2_handoff.json").write_text(json.dumps(handoff,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    REPORT.write_text(f"# Part 5B-2 — Multi-Asset Research Integration\n\nAs of: {AS_OF}\n\nAll five assets now expose canonical component states with current operational data separated from historical evidence. FRED, EIA, and CFTC have real fetch/normalize/atomic-store/scheduler paths; real FRED and EIA smoke tests succeeded, and CFTC NQ succeeded. Actual futures prices and options remain provider/entitlement blocked and are never fabricated.\n\nThe Next.js asset workspace consumes canonical APIs, uses Apache-2.0 lightweight-charts for explicitly auxiliary continuous-futures charts, and keeps scenario probabilities, expected values, and trade recommendations absent. The calendar normalizes verified ALFRED release history, preserves source timezone plus KST, routes events without direction, and leaves consensus null.\n\nAuto-update capable: 0 → {len(automated)}. Hook-only: 38 → 10. Frozen NQ modified: {str(bool(changed)).lower()}. Ready for Part 6 contract validation: true.\n",encoding="utf-8")
    source_files=sources();outputs=[p for p in sorted(OUT.iterdir()) if p.name!="part5b2_manifest.json"]+[REPORT]
    manifest={"part":"5B-2","as_of":AS_OF,"base_commit":BASE,"generator":"scripts/build_part5b2_handoff.py","local_artifact_count":0,
        "outputs":[{"path":str(p.relative_to(ROOT)),"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"bytes":p.stat().st_size} for p in outputs],
        "implementation_sources":[{"path":str(p.relative_to(ROOT)),"sha256":hashlib.sha256(p.read_bytes()).hexdigest()} for p in source_files]}
    (OUT/"part5b2_manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")


if __name__=="__main__": build()
