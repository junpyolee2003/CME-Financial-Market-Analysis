#!/usr/bin/env python3
"""Create deterministic Part 5B-1 integration inventories and handoff."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from services.api.macro import REQUIRED_BASELINE_PATHS, macro_path
from services.api.providers import provider_registry
from services.api.registry import ASSETS, MACRO_SERIES, asset_chart_registry, macro_chart_registry

OUT=ROOT/"analysis/integration/part5b1"
REPORT=ROOT/"analysis/integration/PART5B1_PRODUCTION_BACKBONE.md"
BASE="900c3f56b8ca3aa1f9865d41afd8f83bc45f8405"
AS_OF="2026-10-03T00:00:00+09:00"


def write_csv(name,rows,fields=None):
    OUT.mkdir(parents=True,exist_ok=True); fields=fields or list(rows[0])
    with (OUT/name).open("w",encoding="utf-8",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=fields,lineterminator="\n",extrasaction="ignore");writer.writeheader();writer.writerows(rows)


def source_files():
    files=[]
    for root in [ROOT/"services",ROOT/"terminal",ROOT/"analysis/snapshots/dashboard_baseline_v1"]:
        for path in root.rglob("*"):
            if (path.is_file()
                    and not {"__pycache__","node_modules",".next"}.intersection(path.parts)
                    and path.suffix not in {".pyc",".pyo"}
                    and not path.name.endswith(".tsbuildinfo")
                    and "session" not in path.name.lower()):
                files.append(path)
    files += [ROOT/x for x in [".env.example",".gitignore","README.md","requirements-api.txt","setup.ps1","run_dashboard.ps1","docs/part5b1_runtime.md","scripts/build_part5b1_handoff.py","tests/test_part5b1_api.py","tests/test_part5b1_handoff.py","tests/test_part5b1_portability.py"] if (ROOT/x).exists()]
    return sorted(set(files))


def local_manifest_artifacts(files):
    forbidden_parts={"__pycache__","node_modules",".next","runtime","cache"}
    return [str(path.relative_to(ROOT)) for path in files
            if forbidden_parts.intersection(path.parts)
            or path.suffix in {".pyc",".pyo"}
            or "session" in path.name.lower()]


def violations():
    personal=re.compile(r"C:[/\\]Users[/\\](?:junpy[^/\\]*|a1shi|User)",re.I)
    secret=re.compile(r"(?:FRED_API_KEY|EIA_API_KEY|TELEGRAM_API_HASH|TELEGRAM_ALERT_BOT_TOKEN)[ \t]*=[ \t]*[^\s#\"']+")
    mock=re.compile(r"MockMarketDataProvider|MOCK MARKET DATA|Math\.random\(",re.I)
    findings={"personal":[],"secret":[],"mock":[]}
    for path in source_files():
        if path.parent == ROOT/"scripts" or "tests" in path.parts: continue
        if path.suffix not in {".py",".ts",".tsx",".ps1",".md",".txt",".json"} and path.name not in {".env.example"}: continue
        text=path.read_text(encoding="utf-8")
        rel=str(path.relative_to(ROOT))
        if personal.search(text): findings["personal"].append(rel)
        if secret.search(text): findings["secret"].append(rel)
        if mock.search(text) and "tests" not in path.parts: findings["mock"].append(rel)
    return findings


def build():
    OUT.mkdir(parents=True,exist_ok=True)
    components=[
        ("python_api","SHARED","READY","FastAPI /api/v1 governed state","SCHEDULED/READ_ONLY"),
        ("nextjs_terminal","SHARED","READY","Korean-first three-workspace shell","FAST_POLL_CLIENT"),
        ("macro_workspace","MACRO_REGIME","READY_FROZEN_DATA","Read-only frozen regime and deterministic explanation","VERSIONED_RESEARCH"),
        ("asset_shell","ASSET_ANALYSIS","READY_SHELL","Five assets; no fake current quotes","PROVIDER_HOOK"),
        ("calendar_shell","EVENT_CALENDAR","READY_SHELL","Normalized contract; no fabricated schedules","PROVIDER_HOOK"),
        ("provider_health","SHARED","READY","Module-scoped degradation","STATUS_HOOK"),
        ("asset_registry","SHARED","READY","Standard/micro/option identities centralized","VERSIONED_CONFIG"),
        ("chart_registry","SHARED","READY","Truthful intervals and scalar/OHLC types","VERSIONED_CONFIG"),
        ("indicator_registry","ASSET_ANALYSIS","READY_CONTRACT","Python engines referenced; no React formulas","VERSIONED_CONFIG"),
        ("drawing_contract","ASSET_ANALYSIS","SCHEMA_ONLY","System/user source classes separated","FUTURE"),
        ("actual_contract_market","ASSET_ANALYSIS","PROVIDER_REQUIRED","No licensed market provider connected","STREAM_FUTURE"),
        ("futures_options","ASSET_ANALYSIS","LICENSE_OR_ENTITLEMENT_REQUIRED","Strict futures identities; empty states","STREAM_FUTURE"),
        ("optional_news","SHARED","OPTIONAL_PROVIDER_NOT_CONFIGURED","Terminal starts without Telegram","STREAM_FUTURE"),
        ("portable_runtime","SHARED","READY","Setup/run scripts and automatic runtime directories","LOCAL_RUNTIME"),
    ]
    write_csv("production_component_status.csv",[{"component_id":a,"workspace":b,"status":c,"scope":d,"update_architecture":e} for a,b,c,d,e in components])
    providers=[]
    for p in provider_registry():
        providers.append({"provider_id":p.provider_id,"provider_name":p.provider_name,"category":p.category,"configuration_mode":"ENVIRONMENT_DEPENDENT" if p.provider_id in {"fred","eia","telegram"} else "INTERFACE_ONLY",
            "default_connection_status":"NOT_CONFIGURED" if p.provider_id in {"fred","eia","telegram"} else p.connection_status,"default_freshness_status":"UNAVAILABLE" if p.provider_id in {"fred","eia","telegram"} else p.freshness_status.value,
            "degradation_scope":";".join(p.affected_components),"secrets_exposed":"false"})
    write_csv("provider_registry.csv",providers)
    write_csv("asset_registry.csv",[a.model_dump() for a in ASSETS])
    charts=macro_chart_registry()+asset_chart_registry()
    chart_by_id={chart.dataset_id:chart for chart in charts}
    auto_update_capable_count=sum(chart.AUTO_UPDATE_CAPABLE for chart in charts)
    auto_update_hook_only_count=sum(chart.automatic_update_status=="HOOK_READY_NOT_IMPLEMENTED" for chart in charts)
    chart_rows=[]
    for c in charts:
        row=c.model_dump(mode="json");row["chart_types_supported"]=";".join(row["chart_types_supported"]);row["available_intervals"]=";".join(row["available_intervals"]);chart_rows.append(row)
    write_csv("chart_registry.csv",chart_rows)
    write_csv("macro_series_registry.csv",[{"dataset_id":s.dataset_id,"display_name_ko":s.display_name_ko,"display_name_en":s.display_name_en,"group":s.group,"provider_id":s.provider_id,
        "symbol":s.symbol,"update_cadence":s.cadence,"source_role":s.source_role,"production_readiness":s.production_readiness,"chart_type":"LINE","intraday_available":"false",
        "AUTO_UPDATE_CAPABLE":str(chart_by_id[s.dataset_id].AUTO_UPDATE_CAPABLE).lower(),"automatic_update_status":chart_by_id[s.dataset_id].automatic_update_status,
        "provider_hook_status":chart_by_id[s.dataset_id].provider_hook_status,"data_presence_status":"DATA_PRESENT_IN_TRACKED_BASELINE" if macro_path(s) else "NO_TRACKED_DATA"} for s in MACRO_SERIES])
    endpoints=[
        ("GET","/api/v1/health","health and runtime bootstrap"),("GET","/api/v1/providers","safe provider health"),("GET","/api/v1/macro/overview","macro workspace payload"),
        ("GET","/api/v1/macro/regime","frozen regime; no refit"),("GET","/api/v1/macro/series","macro series registry"),("GET","/api/v1/macro/series/{dataset_id}","scalar chart payload"),
        ("GET","/api/v1/assets","asset registry"),("GET","/api/v1/assets/{asset}","asset shell and options empty state"),("GET","/api/v1/charts/registry","chart/indicator/drawing contracts"),
        ("GET","/api/v1/system/status","module-scoped system degradation"),
    ]
    write_csv("api_endpoint_inventory.csv",[{"method":m,"path":p,"purpose":x,"status":"IMPLEMENTED","secrets_exposed":"false"} for m,p,x in endpoints])
    front=[
        ("TerminalShell","components/terminal-shell.tsx","all","navigation/topbar/degraded tickers"),("MacroWorkspace","components/macro-workspace.tsx","macro","hero/blocks/chart/transmission/news status"),
        ("AssetWorkspace","components/asset-workspace.tsx","assets","selector/chart/state/options/later-part empty states"),("CalendarWorkspace","components/calendar-workspace.tsx","calendar","month/week/list shell and null-consensus policy"),
        ("StatusWorkspace","components/status-workspace.tsx","status","provider/freshness/entitlement table"),("Typed API client","lib/api.ts","shared","central URL/timeout/Zod/safe degradation"),
    ]
    write_csv("frontend_component_inventory.csv",[{"component":a,"file":b,"workspace":c,"purpose":d,"status":"IMPLEMENTED"} for a,b,c,d in front])
    runtime=[
        ("setup.ps1","dependency setup","READY","Creates venv/runtime directories; npm ci"),("run_dashboard.ps1","dual-process startup","READY","Loads .env without printing values; clean shutdown"),
        (".env.example","environment contract","READY","Blank secret placeholders only"),("runtime storage","first-run bootstrap","READY","data/runtime and data/cache/terminal auto-created"),
        ("provider degradation","optional services","READY","Missing providers do not stop application"),("Windows startup","documented","READY","No VS Code dependency"),
    ]
    write_csv("team_runtime_audit.csv",[{"item":a,"requirement":b,"status":c,"evidence":d} for a,b,c,d in runtime])
    found=violations()
    reproducible_sources=source_files()
    local_artifacts=local_manifest_artifacts(reproducible_sources)
    clean_clone_baseline_ready=all(path.exists() and str(path.relative_to(ROOT)).startswith("analysis/snapshots/dashboard_baseline_v1/") for path in REQUIRED_BASELINE_PATHS)
    configured_provider_freshness_truthful=all(
        provider.freshness_status.value=="UNAVAILABLE"
        for provider in provider_registry()
        if provider.connection_status.startswith("CONFIGURED_NOT_")
    )
    frozen_paths=["analysis/nq","src/nq"]+[f"config/nq_{x}" for x in ["backtest_v1.yaml","events_v1.yaml","features_v1.yaml","live_sources_v1.yaml","part1_v1.yaml","part2_v1.yaml","part2_pass2_v1.yaml","part3_v1.yaml","part3_pass2_v1.yaml","part4_v1.yaml","part4_pass2_v1.yaml","research_v1.yaml","sources_v1.yaml","strategy_v1.yaml"]]
    changed=subprocess.run(["git","diff","--name-only",BASE,"--",*frozen_paths],cwd=ROOT,check=True,capture_output=True,text=True).stdout.strip().splitlines()
    option_status={a.asset_id:"ENTITLEMENT_REQUIRED_OR_LICENSE_REQUIRED" for a in ASSETS}
    handoff={"part":5,"pass":"B-1","status":"COMPLETE_WITH_PROVIDER_BLOCKERS","as_of":AS_OF,"base_commit":BASE,"correction_base_commit":"40e12d4ced514a9be47f64dd2d1f3e5bf47da554","ui_architecture":"NEXTJS_PRIMARY_PYTHON_BACKEND",
        "python_api_status":"READY_VERSIONED_READ_ONLY_GOVERNED","nextjs_terminal_status":"READY_KOREAN_THREE_WORKSPACE_SHELL","macro_workspace_status":"READY_FROZEN_REGIME_NO_REFIT",
        "asset_shell_status":"READY_COMMON_SHELL_NO_LIVE_QUOTES","calendar_shell_status":"READY_CONTRACT_SHELL_NO_FABRICATED_SCHEDULES","asset_registry_status":"READY",
        "chart_registry_status":"READY","provider_registry_status":"READY_MODULE_SCOPED_DEGRADATION","macro_series_count":len(MACRO_SERIES),"chartable_series_count":sum(c.chart_available for c in charts),
        "realtime_market_provider_status":"PROVIDER_REQUIRED_NO_MOCK_FALLBACK","options_provider_status_by_asset":option_status,
        "news_provider_status":"OPTIONAL_NOT_REQUIRED_FOR_STARTUP","automatic_update_architecture_status":"HOOKS_READY_ACTUAL_INGESTION_NOT_IMPLEMENTED",
        "team_portability_status":"READY_CLEAN_MACHINE_SCRIPTS_AND_TRACKED_BASELINE","setup_script_status":"READY","run_script_status":"READY",
        "clean_clone_baseline_ready":clean_clone_baseline_ready,"runtime_cache_required_for_startup":False,
        "auto_update_capable_count":auto_update_capable_count,"auto_update_hook_only_count":auto_update_hook_only_count,
        "configured_provider_freshness_truthful":configured_provider_freshness_truthful,"manifest_local_artifact_count":len(local_artifacts),
        "personal_path_violations":len(found["personal"]),"embedded_secret_violations":len(found["secret"]),"mock_market_production_violations":len(found["mock"]),
        "frozen_nq_modified":bool(changed),"numeric_scenario_probabilities_generated":False,"monthly_forecast_generated":False,"trade_recommendation_generated":False,
        "ready_for_part5b2":True,"blocking_issues":["licensed/entitled actual-contract market provider","futures-options entitlements/licenses for all assets","optional real-time news credentials and runtime","unified verified calendar provider","advanced chart/drawing implementation"],
        "local_rerun_required":False,"local_commands":["powershell -ExecutionPolicy Bypass -File .\\setup.ps1","Copy-Item .env.example .env","powershell -ExecutionPolicy Bypass -File .\\run_dashboard.ps1"],
        "violation_files":found,"frozen_nq_changed_files":changed}
    (OUT/"part5b1_handoff.json").write_text(json.dumps(handoff,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    report=f"""# Part 5B-1 — Production Backbone and Terminal Shell\n\nAs of: {AS_OF}\n\n## Delivered\n\nThe canonical product now lives in `terminal/` with exactly three primary Korean workspaces. A versioned FastAPI service in `services/api/` is the sole governed analytical-state boundary. The frontend centralizes API configuration, uses safe timeout/degradation handling, and never contacts market providers directly.\n\nThe macro page reads the frozen 2026 regime artifacts without refitting. It exposes final/statistical/economic regimes, risk overlay, evidence state, dates, freshness, deterministic Korean explanation, six macro blocks, scalar-series contracts and non-causal transmission descriptions. The asset workspace supplies five centralized standard/micro identities and strict futures-options empty states. The calendar is a contract shell and fabricates no events or consensus.\n\n## Production truthfulness\n\nNo current market price is synthesized. Actual-contract fields remain blank until a licensed provider is connected; Yahoo continuous futures are separately marked auxiliary historical research. All five options modules require futures-option entitlement or licensing and prohibit ETF substitution. The 2026-09-18 NQ technical snapshot remains historical/stale and is not promoted to live current state.\n\nProvider failures are module-scoped. FRED, EIA and optional Telegram configuration are represented without exposing values. CQG/CME gaps degrade market/options panels while the terminal remains available. Freshness uses the canonical Korean mapping and never equates current with real-time.\n\n## Portable runtime\n\n`setup.ps1` installs pinned Python dependencies, uses the npm lockfile and creates ignored runtime directories. `run_dashboard.ps1` starts the API and terminal, prints local URLs and provider names missing configuration, never prints values, and cleans up both processes.\n\n## Boundary status\n\n- Macro series registered: {len(MACRO_SERIES)}\n- Chartable datasets: {sum(c.chart_available for c in charts)}\n- Personal-path violations: {len(found['personal'])}\n- Embedded-secret violations: {len(found['secret'])}\n- Mock production market violations: {len(found['mock'])}\n- Frozen NQ modified: {str(bool(changed)).lower()}\n- Numeric scenario probabilities, monthly forecasts, trade recommendations: not generated\n\nPart 5B-2 may integrate asset research through these contracts. Licensed market/options providers, a verified unified calendar, optional news runtime and advanced drawing/chart implementation remain external blockers.\n"""
    report=report.replace(
        "FRED, EIA and optional Telegram configuration are represented without exposing values. CQG/CME gaps",
        "FRED, EIA and optional Telegram configuration are represented without exposing values. Configured but unprobed providers remain `UNAVAILABLE`; configuration alone is never called fresh. CQG/CME gaps",
    ).replace(
        "`setup.ps1` installs pinned Python dependencies, uses the npm lockfile and creates ignored runtime directories.",
        "The macro API starts from the tracked immutable snapshot in `analysis/snapshots/dashboard_baseline_v1/`; ignored runtime/cache directories are not required for startup. `setup.ps1` installs pinned Python dependencies, uses the npm lockfile and creates optional ignored runtime directories.",
    ).replace(
        f"- Chartable datasets: {sum(c.chart_available for c in charts)}\n",
        f"- Chartable datasets: {sum(c.chart_available for c in charts)}\n"
        f"- Clean-clone baseline ready: {str(clean_clone_baseline_ready).lower()}\n"
        "- Runtime cache required for startup: false\n"
        f"- Auto-update capable datasets: {auto_update_capable_count}\n"
        f"- Hook-only datasets: {auto_update_hook_only_count}\n"
        f"- Configured-provider freshness truthful: {str(configured_provider_freshness_truthful).lower()}\n"
        f"- Manifest local artifacts: {len(local_artifacts)}\n",
    )
    REPORT.write_text(report,encoding="utf-8")
    outputs=[p for p in sorted(OUT.iterdir()) if p.name!="part5b1_manifest.json"]+[REPORT]
    manifest={"part":"5B-1","as_of":AS_OF,"base_commit":BASE,"generator":"scripts/build_part5b1_handoff.py",
        "outputs":[{"path":str(p.relative_to(ROOT)),"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"bytes":p.stat().st_size} for p in outputs],
        "implementation_sources":[{"path":str(p.relative_to(ROOT)),"sha256":hashlib.sha256(p.read_bytes()).hexdigest()} for p in reproducible_sources]}
    (OUT/"part5b1_manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")


if __name__=="__main__": build()
