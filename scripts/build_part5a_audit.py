#!/usr/bin/env python3
"""Build the Part 5A cross-branch integration audit (no branch checkout/merge)."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis" / "integration" / "part5a"
AS_OF = "2026-10-03T00:00:00Z"

BRANCHES = [
    ("main", "669ad77f2d136cd1efe9f98fe9e353af3c642961", "shared macro/regime and Streamlit baseline"),
    ("NASDAQ100", "8f5758da3ce1002e6e515cb33903948a137a99f2", "frozen NQ Parts 0-4 and common engines"),
    ("feature/dashboard-explicit-regime-recording", "cbcc7a7ab421706a8ec81a40df12711326fdda27", "explicit regime recording and viewer workflow"),
    ("gold", "63db5c540d0aab64505fc61ce447ce2143c4380a", "gold research and Next.js macro terminal"),
    ("silver", "34a58b5efb1bd3e9c3713bb181c3707f77ebc9ee", "silver research and Telegram alert service"),
    ("analysis/wti-first-pass", "1ca3bd6fd7816d7e5be9d5925de49dab05c3f118", "WTI first-pass research"),
    ("NG-Analysis", "2f33019cd1725a5985430fe6c276d120dcdc78c2", "NG Parts 1-3 research"),
]

COMPONENT_FIELDS = [
    "branch", "asset", "file_module", "component_id", "dashboard_workspace", "dashboard_section",
    "purpose", "data_inputs", "historical_or_current", "provider", "update_method", "update_frequency",
    "streaming_capable", "scheduled_polling_capable", "event_triggered_capable", "manual_dependency",
    "auto_update_capable", "team_portable", "absolute_path_dependency", "secret_risk", "PIT_status",
    "lookahead_status", "continuous_vs_actual_contract_status", "roll_status", "survivorship_status",
    "options_identity_status", "freshness_status", "provenance_status", "validation_status",
    "production_readiness", "reuse_decision", "required_action", "target_part", "notes",
]


def write_csv(name: str, rows: list[dict], fields: list[str] | None = None) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fields = fields or list(rows[0])
    with (OUT / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def component(branch: str, asset: str, module: str, cid: str, workspace: str, section: str,
              inputs: str, scope: str, provider: str, update: str, cadence: str,
              readiness: str, decision: str, action: str, target: str, notes: str = "", **overrides) -> dict:
    row = dict.fromkeys(COMPONENT_FIELDS, "NOT_APPLICABLE")
    row.update({
        "branch": branch, "asset": asset, "file_module": module, "component_id": cid,
        "dashboard_workspace": workspace, "dashboard_section": section, "purpose": section,
        "data_inputs": inputs, "historical_or_current": scope, "provider": provider,
        "update_method": update, "update_frequency": cadence, "streaming_capable": "false",
        "scheduled_polling_capable": "false", "event_triggered_capable": "false",
        "manual_dependency": "false", "auto_update_capable": "false", "team_portable": "true",
        "absolute_path_dependency": "false", "secret_risk": "ENV_ONLY_OR_NONE", "PIT_status": "NOT_ASSESSED",
        "lookahead_status": "NO_KNOWN_LOOKAHEAD", "continuous_vs_actual_contract_status": "NOT_APPLICABLE",
        "roll_status": "NOT_APPLICABLE", "survivorship_status": "NOT_APPLICABLE",
        "options_identity_status": "NOT_APPLICABLE", "freshness_status": "NOT_CURRENT",
        "provenance_status": "DOCUMENTED", "validation_status": "AUDITED_NOT_PRODUCTION_VALIDATED",
        "production_readiness": readiness, "reuse_decision": decision, "required_action": action,
        "target_part": target, "notes": notes,
    })
    row.update({k: str(v).lower() if isinstance(v, bool) else v for k, v in overrides.items()})
    return row


def components() -> list[dict]:
    c = []
    c += [
        component("main", "MACRO", "src/regime; analysis/results", "macro_frozen_regime", "MACRO_REGIME", "Current regime hero", "Frozen 31-input regime artifacts", "HISTORICAL_AND_RECONSTRUCTED_CURRENT", "FRED/ALFRED/manual/market", "VERSIONED_RESEARCH", "frozen", "RESEARCH_ONLY", "REUSE", "Expose without refitting; retain vintage caveats", "5B", PIT_status="MIXED_VINTAGE_AWARE", freshness_status="FROZEN"),
        component("main", "MACRO", "src/dashboard; config/dashboard.yaml", "streamlit_macro_dashboard", "MACRO_REGIME", "Macro UI", "Cached macro series and regime records", "CURRENT", "FRED/EODHD/manual", "SCHEDULED", "operator-triggered", "MIGRATION_REQUIRED", "EXTEND", "Reuse Korean cards and regime semantics behind shared APIs", "5B", scheduled_polling_capable=True, manual_dependency=True, notes="Operator refresh; not autonomous production scheduling."),
        component("main", "MACRO", "src/operations/alfred_calendar.py", "alfred_release_calendar", "EVENT_CALENDAR", "Economic events", "ALFRED observations/vintages", "HISTORICAL_AND_RULE_GENERATED", "FRED/ALFRED", "SCHEDULED", "daily/operator", "MIGRATION_REQUIRED", "EXTEND", "Add official event timestamps, actual/consensus schema and scheduler", "5B", scheduled_polling_capable=True, auto_update_capable=True, PIT_status="VINTAGE_AWARE_DATE_RESOLUTION", freshness_status="CHECKED"),
        component("feature/dashboard-explicit-regime-recording", "MACRO", "dashboard/app.py; src/dashboard/jobs.py", "explicit_regime_recording", "MACRO_REGIME", "Current regime hero", "Validated refresh candidate", "CURRENT", "configured macro providers", "EVENT_TRIGGERED", "operator approval", "MIGRATION_REQUIRED", "REUSE", "Preserve explicit provisional/weekly immutable record contract", "5B", event_triggered_capable=True, manual_dependency=True, notes="Manual approval is governance, not a current-state data source."),
        component("feature/dashboard-explicit-regime-recording", "ALL", "src/dashboard/sharing.py; docs/team_dashboard.md", "release_zip_viewer", "SHARED", "Team portability", "GitHub Release ZIP snapshot", "CURRENT_SNAPSHOT", "GitHub Release/manual", "MANUAL_FILE_ONLY", "ad hoc", "MIGRATION_REQUIRED", "REPLACE", "Retain viewer fallback only; replace production delivery with service/API", "5B", manual_dependency=True, team_portable=True, notes="Manual ZIP import is explicitly not production auto-update."),
        component("feature/dashboard-explicit-regime-recording", "MACRO", "dashboard/app.py", "streamlit_korean_ui", "MACRO_REGIME", "Macro UI", "Cached dashboard model", "CURRENT", "internal cache", "VERSIONED_RESEARCH", "on render", "RESEARCH_ONLY", "REUSE", "Port design tokens, labels, cards and detail interactions", "5B"),
        component("gold", "ALL", "macro-terminal/components/terminal.tsx; app", "nextjs_terminal_shell", "SHARED", "Application shell", "API routes and terminal state", "CURRENT", "internal APIs", "FAST_POLL_AND_STREAM", "1s/SSE", "MIGRATION_REQUIRED", "EXTEND", "Use as primary UI shell; integrate governed Python/data APIs", "5B", streaming_capable=True, scheduled_polling_capable=True, auto_update_capable=True),
        component("gold", "ALL", "macro-terminal/app/api/stream/route.ts", "sse_event_stream", "SHARED", "Real-time news", "Redis/PGlite/PostgreSQL events", "CURRENT", "internal", "STREAM", "continuous", "MIGRATION_REQUIRED", "REUSE", "Retain SSE semantics and add provider/status channels", "5B", streaming_capable=True, auto_update_capable=True),
        component("gold", "ALL", "macro-terminal/ingestion; sources/telegram.ts", "telegram_real_news", "MACRO_REGIME", "Real-time macro/news pulse", "WalterBloomberg and FinancialJuice public Telegram", "CURRENT", "Telegram MTProto", "STREAM", "continuous plus 60s reconciliation", "PROVIDER_REQUIRED", "REUSE", "Deploy only with user-authorized credentials and source terms", "5B", streaming_capable=True, scheduled_polling_capable=True, auto_update_capable=True, secret_risk="ENV_AND_PRIVATE_SESSION_REQUIRED", freshness_status="HEARTBEAT_GOVERNED", provenance_status="SOURCE_MESSAGE_IDS_AND_TIMESTAMPS"),
        component("gold", "ALL", "macro-terminal/server/market.ts; scripts/mock.ts", "macro_terminal_mock_market", "ASSET_ANALYSIS", "Asset header/live chart", "Synthetic market context", "CURRENT_SIMULATION", "mock", "GENERATED_DEMO", "development", "REJECTED", "REJECT", "Never expose as production; replace with licensed actual-contract provider", "5B", notes="README explicitly states MOCK MARKET DATA."),
        component("gold", "ALL", "macro-terminal/server/db.ts; local-db.ts; prisma", "terminal_storage", "SHARED", "Production deployment", "News/events/settings/checkpoints", "CURRENT", "PGlite/PostgreSQL", "EVENT_TRIGGERED", "continuous", "MIGRATION_REQUIRED", "REUSE", "Reuse migrations, idempotency, local/prod split and health checks", "5B", event_triggered_capable=True, auto_update_capable=True),
        component("gold", "ALL", "macro-terminal/core/analyzer.ts", "rule_news_classifier", "MACRO_REGIME", "News routing/transmission", "Normalized headlines", "CURRENT", "deterministic rules", "EVENT_TRIGGERED", "per event", "RESEARCH_ONLY", "REUSE", "Use for routing/explanation only; exclude direction from model weights until validated", "6", event_triggered_capable=True, auto_update_capable=True, validation_status="ROUTING_VALIDATION_ONLY_DIRECTION_UNVALIDATED"),
        component("gold", "GC", "src/analysis/gold_macro.py; analysis/results/gold", "gold_macro_research", "ASSET_ANALYSIS", "Macro/Historical Evidence", "real yields,DXY,macro regimes,GC auxiliary", "HISTORICAL", "FRED/Yahoo auxiliary", "VERSIONED_RESEARCH", "manual run", "RESEARCH_ONLY", "REUSE", "Register evidence outputs; preserve auxiliary futures caveats", "5B", PIT_status="MIXED_RESEARCH", continuous_vs_actual_contract_status="AUXILIARY_CONTINUOUS", roll_status="AUDITED_LIMITED"),
        component("NASDAQ100", "NQ", "src/nq/macro_relationship.py", "nq_macro_evidence", "ASSET_ANALYSIS", "Macro/Historical Evidence", "frozen macro plus NQ auxiliary continuous", "HISTORICAL", "repository snapshots", "VERSIONED_RESEARCH", "frozen", "RESEARCH_ONLY", "REUSE", "Expose frozen results read-only", "5B", PIT_status="FROZEN_GOVERNED", continuous_vs_actual_contract_status="AUXILIARY_CONTINUOUS", roll_status="SENSITIVITY_AVAILABLE"),
        component("NASDAQ100", "NQ", "src/nq/fundamental_relationship.py; fundamentals.py", "nq_fundamentals", "ASSET_ANALYSIS", "Fundamentals", "SEC/NDX universe/earnings", "HISTORICAL_AND_CURRENT_SCHEMA", "SEC/Alpha Vantage optional", "SCHEDULED", "on demand", "MIGRATION_REQUIRED", "EXTEND", "Add production scheduler/provider health; retain PIT/revision exclusions", "5B", scheduled_polling_capable=True, PIT_status="RELEASE_AWARE_WITH_AUDIT", survivorship_status="CURRENT_UNIVERSE_LIMITATIONS_SURFACED"),
        component("NASDAQ100", "NQ", "src/nq/market_driver_relationship.py", "nq_market_driver_cross_asset", "ASSET_ANALYSIS", "Market Drivers/Cross-Asset", "rates,liquidity,CFTC,cross-assets", "HISTORICAL", "FRED/CFTC/Yahoo auxiliary", "VERSIONED_RESEARCH", "frozen", "RESEARCH_ONLY", "REUSE", "Expose association/lead-lag/stability without causal claims", "5B", PIT_status="MIXED_PIT_FLAGS", roll_status="SENSITIVITY_AVAILABLE"),
        component("NASDAQ100", "ALL", "src/nq/technical.py; config/technical_engine_v1.yaml", "common_technical_engine", "ASSET_ANALYSIS", "Technical auto-overlays", "OHLCV bars", "HISTORICAL_AND_CURRENT_SCHEMA", "provider-neutral", "EVENT_TRIGGERED", "per bar", "MIGRATION_REQUIRED", "REUSE", "Connect fresh actual-contract bars and chart overlay schema", "5B", event_triggered_capable=True, auto_update_capable=True, freshness_status="NQ_CURRENT_STALE", validation_status="DETERMINISTIC_ENGINE_RESEARCH_VALIDATED"),
        component("NASDAQ100", "ALL", "src/nq/options.py; config/options_engine_v1.yaml", "common_futures_options_engine", "ASSET_ANALYSIS", "Futures Options", "actual futures options chains", "CURRENT_AND_ARCHIVE_SCHEMA", "CQG/CME interfaces", "EVENT_TRIGGERED", "provider cadence", "ENTITLEMENT_REQUIRED", "EXTEND", "Connect entitled NQ/GC/SI/CL/NG futures-options providers; no ETF substitution", "5B", event_triggered_capable=True, options_identity_status="FUTURES_OPTIONS_ONLY_ENFORCED", freshness_status="NO_CURRENT_CHAIN", validation_status="INTERFACE_COMPLETE_EMPIRICAL_RESEARCH_DEFERRED"),
        component("NASDAQ100", "NQ", "analysis/nq/results/part4", "nq_technical_evidence", "ASSET_ANALYSIS", "Technical/Historical Evidence", "Yahoo NQ=F auxiliary through 2026-09-18", "HISTORICAL", "Yahoo auxiliary", "VERSIONED_RESEARCH", "frozen", "RESEARCH_ONLY", "REUSE", "Expose stale label and non-significant global-FDR findings", "5B", freshness_status="STALE", continuous_vs_actual_contract_status="AUXILIARY_CONTINUOUS_NOT_VALID_FOR_EXACT_PNL", roll_status="SENSITIVITY_WARNINGS"),
        component("silver", "SI", "src/analysis/silver_research.py; config/silver_research_v1.yaml; analysis/results/silver_research", "silver_integrated_research", "ASSET_ANALYSIS", "Macro/Fundamentals/Technical/Curve/CFTC", "SI auxiliary,macro,CFTC,curve", "HISTORICAL_AND_SNAPSHOT_CURRENT", "Yahoo/CFTC/repository snapshots", "VERSIONED_RESEARCH", "manual snapshot/run", "MIGRATION_REQUIRED", "EXTEND", "Remove personal snapshot path; split current from history; automate legal providers; retain diagnostics", "5B", manual_dependency=True, team_portable=False, absolute_path_dependency=True, PIT_status="MIXED_AUDITED", continuous_vs_actual_contract_status="AUXILIARY_AND_LIVE_CURVE_MIXED", roll_status="SENSITIVITY_AVAILABLE", freshness_status="SNAPSHOT"),
        component("silver", "SI", "analysis/results/silver_research/si_trade_plan.csv; si_risk_plan.csv", "silver_trade_risk", "ASSET_ANALYSIS", "Trade/Risk", "research states and levels", "SNAPSHOT_CURRENT", "derived research", "VERSIONED_RESEARCH", "manual run", "RESEARCH_ONLY", "FIX", "Treat as unvalidated structure only; remove production approval implication", "7", manual_dependency=True, validation_status="UNVALIDATED_STRATEGY_STRUCTURE"),
        component("silver", "ALL", "telegram_alerts", "silver_telegram_alerts", "SHARED", "News/notifications", "Telegram channels/web fallback/events", "CURRENT", "Telegram and configured sources", "STREAM_AND_SCHEDULED", "continuous/cron", "MIGRATION_REQUIRED", "EXTEND", "Consolidate with macro-terminal ingestion; preserve dedupe/health/fallback tests", "5B", streaming_capable=True, scheduled_polling_capable=True, auto_update_capable=True, secret_risk="ENV_CREDENTIALS_REQUIRED"),
        component("analysis/wti-first-pass", "CL", "src/analysis/wti.py; analysis/results/wti_first_pass", "wti_first_pass_research", "ASSET_ANALYSIS", "Fundamentals/Curve/CFTC/Macro", "EIA inventories,Cushing,products,SPR,CFTC,CL auxiliary", "HISTORICAL_AND_SNAPSHOT_CURRENT", "EIA/CFTC/Yahoo auxiliary", "VERSIONED_RESEARCH", "manual run", "MIGRATION_REQUIRED", "EXTEND", "Automate EIA/CFTC and actual-contract curve; register provenance/freshness", "5B", manual_dependency=True, PIT_status="MIXED_AUDITED", continuous_vs_actual_contract_status="AUXILIARY_CONTINUOUS_PLUS_CURVE", roll_status="SENSITIVITY_AVAILABLE", freshness_status="SNAPSHOT"),
        component("NG-Analysis", "NG", "src/analysis/ng_macro.py; results/ng/part1", "ng_macro_research", "ASSET_ANALYSIS", "Macro/Historical Evidence", "NG auxiliary and frozen macro", "HISTORICAL", "repository snapshots", "VERSIONED_RESEARCH", "versioned", "RESEARCH_ONLY", "REUSE", "Register frozen evidence and roll sensitivity", "5B", continuous_vs_actual_contract_status="AUXILIARY_CONTINUOUS", roll_status="SENSITIVITY_AVAILABLE"),
        component("NG-Analysis", "NG", "src/analysis/ng_fundamentals.py; results/ng/part2", "ng_fundamentals_weather", "ASSET_ANALYSIS", "Fundamentals/Positioning/Curve", "EIA storage,production,LNG,NOAA weather,CFTC,ENSO", "HISTORICAL_AND_SNAPSHOT_CURRENT", "EIA/NOAA/CFTC", "VERSIONED_RESEARCH", "manual run", "MIGRATION_REQUIRED", "EXTEND", "Add scheduled incremental ingestion and normalized freshness/provenance", "5B", manual_dependency=True, scheduled_polling_capable=True, PIT_status="RELEASE_AWARE_MIXED", freshness_status="SNAPSHOT"),
        component("NG-Analysis", "NG", "src/analysis/ng_strategy.py; results/ng/part3", "ng_current_strategy_bundle", "ASSET_ANALYSIS", "Technical/Scenario/Trade/Risk/Events", "current snapshots,curve,weather,CFTC,news", "SNAPSHOT_CURRENT", "mixed public and unavailable terminal sources", "VERSIONED_RESEARCH", "manual run", "RESEARCH_ONLY", "FIX", "Reuse schemas; do not present scenarios/trades as validated production decisions", "6/7", manual_dependency=True, freshness_status="PARTIAL", validation_status="UNVALIDATED_SCENARIO_AND_TRADE_STRUCTURE"),
        component("NG-Analysis", "NG", "analysis/results/ng/part3/options_snapshot.csv", "ng_options_attempt", "ASSET_ANALYSIS", "Futures Options", "no reliable terminal-specific chain", "CURRENT", "unavailable", "MANUAL_FILE_ONLY", "none", "LICENSE_REQUIRED", "REJECT", "Do not ingest blank/partial attempt; use common futures-options engine with licensed NG chain", "5B", manual_dependency=True, options_identity_status="FUTURES_IDENTITY_TARGET_BUT_CHAIN_UNAVAILABLE", freshness_status="UNAVAILABLE", provenance_status="UNAVAILABLE_EXPLICIT"),
        component("NG-Analysis", "NG", "analysis/results/ng/part3/catalyst_calendar.csv", "ng_catalyst_calendar", "EVENT_CALENDAR", "EIA/CFTC/ENSO/expiry/events", "rule-generated recurring dates and partial events", "CURRENT_AND_FUTURE", "EIA/CFTC/NOAA/rules", "VERSIONED_RESEARCH", "snapshot", "MIGRATION_REQUIRED", "EXTEND", "Verify official schedules, automate updates, retain no-consensus nulls", "5B", manual_dependency=True, event_triggered_capable=False, freshness_status="SNAPSHOT", provenance_status="ROW_LEVEL_SOURCE_NOT_FULLY_NORMALIZED"),
    ]
    return c


ASSET_SECTIONS = ["Asset header", "Live chart", "Current State", "Macro", "Fundamentals", "Market Drivers", "Technical", "Futures Curve", "Positioning/CFTC", "Futures Options", "Cross-Asset", "Events", "Historical Evidence", "Scenario", "Monthly Forward Outlook", "Investment Strategy/Risk"]
ASSETS = {"NQ": "NASDAQ-100", "GC": "Gold", "SI": "Silver", "CL": "WTI", "NG": "Natural Gas"}


def gap_rows() -> list[dict]:
    rows = []
    def add(ws, asset, component_name, status, evidence, action, order):
        rows.append({"dashboard_workspace": ws, "asset": asset, "component": component_name, "status": status,
                     "evidence": evidence, "required_action": action, "part5b_order": order})
    macro = {
        "Current regime hero": ("READY", "Streamlit regime card and frozen regime artifacts", "Expose through shared service"),
        "Regime explanation": ("PARTIAL", "Korean dashboard copy; no unified cross-asset narrative API", "Formalize explanation payload"),
        "Growth": ("READY", "Frozen macro input block", "Register series"), "Inflation": ("READY", "Frozen macro input block", "Register series"),
        "Employment": ("READY", "Frozen macro input block", "Register series"), "Rates": ("READY", "FRED rate series", "Register series"),
        "Yield curve": ("READY", "Dashboard yield curve and spreads", "Port component"), "Real yields": ("READY", "FRED and asset research", "Register series"),
        "Liquidity": ("PARTIAL", "NQ driver research has PIT-unclear current-only components", "Label PIT and automate"),
        "Credit": ("PARTIAL", "HY OAS/BAA available; freshness uneven", "Normalize health"),
        "Volatility": ("PARTIAL", "VIX available; VXN/MOVE coverage/provider limits", "Add licensed/approved sources"),
        "Dollar": ("READY", "DXY auxiliary series and dashboard", "Register auxiliary status"),
        "Macro chart": ("PARTIAL", "Streamlit Plotly chart", "Move to common chart registry"),
        "Regime history": ("READY", "Frozen history and explicit records", "Reuse read-only"), "Regime overlay": ("READY", "Streamlit overlay charts", "Port overlay contract"),
        "Macro → asset transmission": ("PARTIAL", "Asset research and news rules exist separately", "Unify explanatory links; no causal claims"),
        "Real-time macro/news pulse": ("PARTIAL", "Real Telegram path requires user credentials", "Integrate graceful offline state"),
        "Data health": ("PARTIAL", "Streamlit manifests and terminal health APIs", "Unify schema and Korean statuses"),
    }
    for name, (s, e, a) in macro.items(): add("MACRO_REGIME", "MACRO", name, s, e, a, "2")
    base_status = {
        "NQ": {"Macro":"READY", "Fundamentals":"PARTIAL", "Market Drivers":"READY", "Technical":"PARTIAL", "Positioning/CFTC":"READY", "Cross-Asset":"READY", "Events":"PARTIAL", "Historical Evidence":"READY"},
        "GC": {"Macro":"READY", "Historical Evidence":"READY"},
        "SI": {"Macro":"READY", "Fundamentals":"PARTIAL", "Technical":"PARTIAL", "Futures Curve":"PARTIAL", "Positioning/CFTC":"READY", "Cross-Asset":"PARTIAL", "Events":"PARTIAL", "Historical Evidence":"READY", "Investment Strategy/Risk":"PARTIAL"},
        "CL": {"Macro":"READY", "Fundamentals":"PARTIAL", "Futures Curve":"PARTIAL", "Positioning/CFTC":"READY", "Historical Evidence":"READY"},
        "NG": {"Macro":"READY", "Fundamentals":"PARTIAL", "Technical":"PARTIAL", "Futures Curve":"PARTIAL", "Positioning/CFTC":"READY", "Events":"PARTIAL", "Historical Evidence":"READY", "Scenario":"PARTIAL", "Investment Strategy/Risk":"PARTIAL"},
    }
    for asset in ASSETS:
        for sec in ASSET_SECTIONS:
            status = base_status.get(asset, {}).get(sec, "MISSING")
            if sec in {"Asset header", "Live chart", "Current State"}: status = "MIGRATION_REQUIRED"
            if sec == "Futures Options": status = "BLOCKED_LICENSE"
            evidence = "Existing audited research artifact" if status in {"READY", "PARTIAL"} else "No production component in audited branches"
            if status == "BLOCKED_LICENSE": evidence = "Provider-neutral engine exists; actual futures-options chain absent"
            add("ASSET_ANALYSIS", asset, sec, status, evidence, "Integrate under common contract" if status != "MISSING" else "Implement after provider/schema prerequisites", "3")
    for name, status, evidence in [
        ("Shared live chart", "MIGRATION_REQUIRED", "No production actual-contract multi-interval chart"),
        ("Chart registry", "PARTIAL", "NQ catalogs exist; no cross-branch registry"), ("Indicators", "PARTIAL", "Common technical engine exists"),
        ("Drawing tools", "MISSING", "Neither UI provides TradingView-like drawings"), ("Technical auto-overlays", "PARTIAL", "Deterministic NQ engine exists"),
        ("Cross-Asset", "PARTIAL", "NQ research strongest; uneven assets"), ("Historical Evidence", "PARTIAL", "Governed evidence exists but schemas differ"),
        ("Bull/Base/Bear", "PARTIAL", "NG structure only; uncalibrated"), ("Monthly Forward Outlook", "MISSING", "No validated monthly forecast"),
        ("Expected Value", "MISSING", "Part 6 calibration required"), ("Trade/Risk", "PARTIAL", "Silver/NG unvalidated structures")]:
        add("ASSET_ANALYSIS", "ALL", name, status, evidence, "Build shared contract; preserve validation labels", "3")
    option_metrics = ["ATM IV", "25-delta skew", "Put/Call Volume", "Put/Call OI", "Expected Move", "IV term structure", "strike-level volume", "strike-level OI", "expiry concentration", "top call OI strikes", "top put OI strikes", "IV/skew changes", "Greeks", "Call Wall candidate", "Put Wall candidate", "Max Pain", "Gamma concentration", "Expiry gamma", "Dealer GEX", "Dealer positioning", "Gamma Flip"]
    for name in option_metrics:
        status = "BLOCKED_LICENSE" if name not in {"Dealer GEX", "Dealer positioning", "Gamma Flip"} else "BLOCKED_PROVIDER"
        add("ASSET_ANALYSIS", "ALL", f"Options — {name}", status, "No entitled multi-asset futures-options chain/history", "Observe/derive with explicit classification; assumption-dependent dealer metrics excluded by default", "4")
    calendar = ["monthly view", "weekly view", "list view", "economic events", "earnings", "EIA", "CFTC", "OPEC", "futures expiry", "options expiry", "first notice", "last trade", "roll", "unscheduled events", "event detail", "prior", "consensus", "actual", "revision", "surprise", "affected assets", "transmission", "scenario linkage", "forecast recalculation", "chart marker linkage"]
    partial = {"economic events", "earnings", "EIA", "CFTC", "futures expiry", "last trade", "roll", "prior", "actual", "affected assets", "transmission"}
    for name in calendar:
        status = "PARTIAL" if name in partial else "MISSING"
        add("EVENT_CALENDAR", "ALL", name, status, "ALFRED/NG/NQ fragments" if status == "PARTIAL" else "No unified implementation", "Build normalized official-source event service; keep consensus null when absent", "5")
    infra = {
        "real-time news":"PARTIAL", "notifications":"PARTIAL", "provider health":"PARTIAL", "data/model status":"PARTIAL",
        "team portability":"MIGRATION_REQUIRED", "automatic update":"MIGRATION_REQUIRED", "graceful degradation":"PARTIAL",
        "local startup":"PARTIAL", "production deployment":"PARTIAL",
    }
    for name, status in infra.items(): add("SHARED", "ALL", name, status, "Capabilities distributed across Streamlit and macro-terminal", "Consolidate without copying secrets or mock market data", "1")
    return rows


def build() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    inventory = [{"branch": b, "head": h, "audited_ref": b if b in {"main", "NASDAQ100", "NG-Analysis"} else f"origin/{b}",
                  "role": role, "audit_method": "git tree/show without checkout or merge", "merged": "false"} for b, h, role in BRANCHES]
    write_csv("branch_inventory.csv", inventory)
    comps = components()
    write_csv("component_audit.csv", comps, COMPONENT_FIELDS)
    gaps = gap_rows()
    write_csv("dashboard_component_gap_map.csv", gaps)

    asset_driver_map = {
        "NQ": ["macro","rates","real rates","liquidity","credit","VIX/VXN","fundamentals/earnings","breadth","positioning","technical","options","cross-asset","events"],
        "GC": ["real yields","DXY","inflation","Fed","central-bank demand","ETF flows","CFTC","curve","technical","options","cross-asset","events"],
        "SI": ["Gold linkage","real yields","DXY","industrial demand","growth","China","Copper","solar context","CFTC","seasonality","curve","technical","options","cross-asset","events"],
        "CL": ["EIA inventories","Cushing","gasoline","distillates","SPR","production","refinery utilization","imports/exports","curve","CFTC","OPEC","geopolitics","technical","options","cross-asset","events"],
        "NG": ["storage","production","LNG","feedgas","weather","HDD/CDD","ENSO","seasonality","curve","CFTC","pipeline/terminal events","technical","options","cross-asset","events"],
    }
    strong = {"NQ":{"macro","rates","real rates","positioning","cross-asset"}, "GC":{"real yields","DXY","inflation","Fed"},
              "SI":{"Gold linkage","real yields","DXY","CFTC","seasonality","curve","technical"},
              "CL":{"EIA inventories","Cushing","gasoline","distillates","SPR","production","curve","CFTC"},
              "NG":{"storage","production","LNG","weather","HDD/CDD","ENSO","seasonality","curve","CFTC","technical","events"}}
    asset_rows=[]
    for asset, drivers in asset_driver_map.items():
        for driver in drivers:
            status = "READY_RESEARCH" if driver in strong[asset] else ("BLOCKED_LICENSE" if driver == "options" else "MISSING_OR_PARTIAL")
            asset_rows.append({"asset":asset,"display_name":ASSETS[asset],"target_driver":driver,"coverage_status":status,
                               "production_current_ready":"false","evidence_note":"Research-ready does not imply production current-state readiness."})
    write_csv("asset_coverage_matrix.csv", asset_rows)

    pipeline_rows=[]
    for c in comps:
        pipeline_rows.append({k:c[k] for k in ["component_id","branch","asset","provider","update_method","update_frequency","historical_or_current","PIT_status","lookahead_status","continuous_vs_actual_contract_status","roll_status","survivorship_status","freshness_status","provenance_status","production_readiness"]})
    write_csv("data_pipeline_audit.csv", pipeline_rows)
    auto_rows=[]
    for c in comps:
        status = "READY" if c["auto_update_capable"] == "true" and c["manual_dependency"] == "false" and c["production_readiness"] not in {"MIGRATION_REQUIRED","REJECTED","LICENSE_REQUIRED","ENTITLEMENT_REQUIRED","PROVIDER_REQUIRED"} else "MIGRATION_REQUIRED"
        auto_rows.append({"component_id":c["component_id"],"branch":c["branch"],"update_method":c["update_method"],"streaming_capable":c["streaming_capable"],"scheduled_polling_capable":c["scheduled_polling_capable"],"event_triggered_capable":c["event_triggered_capable"],"manual_dependency":c["manual_dependency"],"AUTO_UPDATE_CAPABLE":c["auto_update_capable"],"audit_status":status,"required_action":c["required_action"]})
    write_csv("auto_update_audit.csv", auto_rows)
    portable_rows=[]
    for c in comps:
        status = "READY" if c["team_portable"] == "true" and c["absolute_path_dependency"] == "false" and c["secret_risk"] in {"ENV_ONLY_OR_NONE"} and c["manual_dependency"] == "false" else "MIGRATION_REQUIRED"
        portable_rows.append({"component_id":c["component_id"],"branch":c["branch"],"TEAM_PORTABLE":c["team_portable"],"absolute_path_dependency":c["absolute_path_dependency"],"manual_dependency":c["manual_dependency"],"secret_risk":c["secret_risk"],"audit_status":status,"required_action":c["required_action"]})
    portable_rows += [
        {"component_id":"silver_snapshot_cli_default","branch":"silver","TEAM_PORTABLE":"false","absolute_path_dependency":"true","manual_dependency":"true","secret_risk":"NONE","audit_status":"MIGRATION_REQUIRED","required_action":"Remove documented/developer-specific snapshot path assumptions; use repo config/CLI."},
        {"component_id":"legacy_windows_shortcut_documentation","branch":"main and derivatives","TEAM_PORTABLE":"false","absolute_path_dependency":"true","manual_dependency":"true","secret_risk":"NONE","audit_status":"MIGRATION_REQUIRED","required_action":"Replace C:/Users/a1shi OneDrive example with dynamic known-folder documentation."},
        {"component_id":"wti_source_provenance_path","branch":"analysis/wti-first-pass","TEAM_PORTABLE":"false","absolute_path_dependency":"true","manual_dependency":"true","secret_risk":"NONE","audit_status":"MIGRATION_REQUIRED","required_action":"Preserve hashes but replace C:/Users/a1shi source-path requirement with configured portable acquisition."},
        {"component_id":"telegram_session_default","branch":"gold","TEAM_PORTABLE":"true","absolute_path_dependency":"false","manual_dependency":"true","secret_risk":"PRIVATE_SESSION_FILE","audit_status":"MIGRATION_REQUIRED","required_action":"First-run authenticated bootstrap; never distribute session."},
    ]
    write_csv("team_portability_audit.csv", portable_rows)

    options_rows=[]
    for asset in ASSETS:
        options_rows.append({"asset":asset,"required_identity":f"{asset} futures options","ETF_substitution_allowed":"false","current_chain_status":"UNAVAILABLE",
                             "engine_status":"PROVIDER_NEUTRAL_INTERFACE_READY","provider_status":"CQG_ENTITLEMENT_OR_CME_LICENSE_REQUIRED","history_status":"DEFERRED_LICENSE_REQUIRED",
                             "production_readiness":"LICENSE_REQUIRED","observed_derived_policy":"OBSERVED/DERIVED/ASSUMPTION_DEPENDENT required","notes":"NG partial attempt is not a usable chain." if asset=="NG" else "No ETF/proxy substitution."})
    write_csv("options_integration_audit.csv", options_rows)
    calendar_rows = [
        ("ALFRED release calendar","main","FRED/ALFRED","date-level vintage/release logic","PARTIAL","Add official timestamps and unified fields; no intraday claim"),
        ("NG catalyst calendar","NG-Analysis","EIA/CFTC/NOAA/rules","snapshot and rule-generated","MIGRATION_REQUIRED","Automate and verify expiry/official schedules"),
        ("NDX earnings coverage","NASDAQ100","SEC/Alpha Vantage optional","partial schemas/data","PARTIAL","Add approved current provider and official timestamps"),
        ("CFTC release logic","NASDAQ100/NG-Analysis","CFTC","recurring/rule-derived","PARTIAL","Reconcile holiday exceptions with official schedule"),
        ("Futures expiry logic","NG-Analysis","rule-generated","calculated verify with broker","PARTIAL","Use exchange contract calendar; add first notice/options expiry/roll"),
        ("Consensus","ALL","none approved","null","BLOCKED_PROVIDER","Never invent consensus"),
    ]
    write_csv("calendar_integration_audit.csv", [{"calendar_component":a,"branch":b,"provider":p,"update_mode":u,"status":s,"required_action":r} for a,b,p,u,s,r in calendar_rows])

    chart_requirements = [
        ("CANDLE and LINE","PARTIAL","Plotly/technical engines exist; no final shared actual-contract chart"),
        ("LINE-only scalar series","READY","Streamlit line charts exist"), ("1m/5m/15m/1h/4h/1D/1W","BLOCKED_PROVIDER","No licensed complete interval feed"),
        ("zoom/pan/crosshair/tooltip/fullscreen","PARTIAL","Plotly covers most; fullscreen/common shell incomplete"),
        ("SMA/EMA/Bollinger","READY","Common technical engine"), ("support/resistance/trendline/Fibonacci","READY","Deterministic engine; chart adapter needed"),
        ("options strikes","BLOCKED_LICENSE","No chains"), ("event markers","PARTIAL","Events exist; chart linkage missing"),
        ("Volume/relative volume/RSI/MACD/ATR","PARTIAL","Research outputs available; multi-panel UI absent"),
        ("user drawings","MISSING","No persistent drawing toolkit"), ("system/user drawing separation","MISSING","Contract required"),
        ("confirmed swings/breakouts/H&S/candlesticks","PARTIAL","NQ deterministic research engine exists"),
        ("never fabricate OHLC","READY","Required contract; scalar series line-only"),
    ]
    write_csv("chart_engine_requirements.csv", [{"requirement":a,"status":s,"evidence_or_gap":e,"recommended_action":"Implement reusable Next.js chart adapter with Python-produced overlays"} for a,s,e in chart_requirements])

    ui_rows=[]
    requirements=[
        ("real-time streaming","PARTIAL","READY","Next.js"),("SSE/WebSocket","MISSING","READY_SSE","Next.js"),
        ("TradingView-like interaction","PARTIAL","PARTIAL","Next.js"),("multi-panel chart","PARTIAL","MISSING","Next.js"),
        ("drawing tools","MISSING","MISSING","Next.js"),("indicator controls","PARTIAL","PARTIAL","Next.js"),
        ("Korean UI","READY","PARTIAL","Streamlit assets"),("responsive desktop layout","PARTIAL","READY","Next.js"),
        ("event drawer","MISSING","PARTIAL","Next.js"),("live status","PARTIAL","READY","Next.js"),
        ("team installation","PARTIAL","PARTIAL","Hybrid backend packaging"),("local Windows startup","READY","READY","Both"),
        ("production deployment","MISSING","PARTIAL","Next.js"),("reuse Python research","READY","MISSING_DIRECT","Python API backend"),
    ]
    for req,st,nx,pref in requirements:
        ui_rows.append({"requirement":req,"streamlit_status":st,"nextjs_macro_terminal_status":nx,"preferred_layer":pref,"decision_note":"Evidence-based capability comparison; no migration performed."})
    write_csv("ui_technology_decision.csv", ui_rows)

    reuse_rows=[{"component_id":c["component_id"],"branch":c["branch"],"asset":c["asset"],"reuse_decision":c["reuse_decision"],"required_action":c["required_action"],"target_part":c["target_part"]} for c in comps]
    write_csv("reuse_plan.csv", reuse_rows)

    status_weight={"READY":1.0,"PARTIAL":0.5,"MIGRATION_REQUIRED":0.25,"MISSING":0.0,"BLOCKED_PROVIDER":0.0,"BLOCKED_LICENSE":0.0}
    def coverage(ws, asset=None):
        subset=[r for r in gaps if r["dashboard_workspace"]==ws and (asset is None or r["asset"]==asset)]
        return round(100*sum(status_weight[r["status"]] for r in subset)/len(subset),1) if subset else 0.0
    counts={d:sum(c["reuse_decision"]==d for c in comps) for d in ["REUSE","FIX","EXTEND","REPLACE","REJECT"]}
    auto_ready=sum(r["audit_status"]=="READY" for r in auto_rows); auto_migrate=len(auto_rows)-auto_ready
    port_ready=sum(r["audit_status"]=="READY" for r in portable_rows); port_migrate=len(portable_rows)-port_ready
    handoff={
        "part":5,"pass":"A","status":"COMPLETE_WITH_EXPLICIT_GAPS","as_of":AS_OF,
        "branches_audited":[b for b,_,_ in BRANCHES],"branch_heads":{b:h for b,h,_ in BRANCHES},"frozen_nq_head":BRANCHES[1][1],
        "dashboard_ia_version":"2.0","component_contract_version":"1.0",
        "coverage_method":"weighted READY=1.0, PARTIAL=0.5, MIGRATION_REQUIRED=0.25, MISSING/BLOCKED=0 over gap-map rows",
        "macro_workspace_coverage_pct":coverage("MACRO_REGIME"),
        "nq_workspace_coverage_pct":coverage("ASSET_ANALYSIS","NQ"),"gold_workspace_coverage_pct":coverage("ASSET_ANALYSIS","GC"),
        "silver_workspace_coverage_pct":coverage("ASSET_ANALYSIS","SI"),"wti_workspace_coverage_pct":coverage("ASSET_ANALYSIS","CL"),
        "ng_workspace_coverage_pct":coverage("ASSET_ANALYSIS","NG"),"calendar_workspace_coverage_pct":coverage("EVENT_CALENDAR"),
        "auto_update_ready_component_count":auto_ready,"auto_update_migration_required_count":auto_migrate,
        "team_portable_ready_component_count":port_ready,"team_portable_migration_required_count":port_migrate,
        "reuse_count":counts["REUSE"],"fix_count":counts["FIX"],"extend_count":counts["EXTEND"],"replace_count":counts["REPLACE"],"reject_count":counts["REJECT"],
        "options_current_state":"COMMON_ENGINE_READY; ALL FIVE CURRENT CHAINS/HISTORY BLOCKED BY ENTITLEMENT_OR_LICENSE; NG PARTIAL ATTEMPT REJECTED",
        "calendar_current_state":"FRAGMENTED_PARTIAL; NO UNIFIED MONTH/WEEK/LIST UI; CONSENSUS PROVIDER ABSENT",
        "chart_engine_current_state":"TECHNICAL_CALCULATION_FOUNDATION_READY; LIVE ACTUAL_CONTRACT MULTI_INTERVAL CHART/DRAWINGS MISSING_OR_PROVIDER_BLOCKED",
        "recommended_ui_architecture":"NEXTJS_PRIMARY_PYTHON_BACKEND",
        "streamlit_reuse_status":"REUSE_MACRO_UI_SEMANTICS_AND_OPERATOR_GOVERNANCE; NOT_PRIMARY_FINAL_UI",
        "macro_terminal_reuse_status":"REUSE_AND_EXTEND_UI_SHELL_SSE_NEWS_STORAGE_DEPLOYMENT; REPLACE_MOCK_MARKET_PATHS",
        "ready_for_part5b":True,
        "part5b_implementation_order":["shared contracts/provider health/identity","macro workspace and governed APIs","asset skeleton/chart registry/current-state providers","options entitlement adapters","calendar service and views","scenario/forecast link placeholders pending Part 6 validation"],
        "blocking_issues":["licensed actual-contract real-time/historical feeds","futures-options entitlements/licenses for all five assets","unified official calendar plus approved consensus source","persistent advanced chart drawings","migration from manual snapshots/ZIP workflows","PIT/survivorship limitations in selected research inputs"],
        "local_rerun_required":False,
    }
    (OUT/"part5a_handoff.json").write_text(json.dumps(handoff,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")

    report=f"""# Part 5A — Multi-Branch Dashboard Audit\n\nAudit date: {AS_OF}\n\n## Outcome\n\nAll seven requested refs were inspected with `git tree/show/diff`; no branch was merged, checked out, or cherry-picked. Frozen NQ Parts 0–4 remain unchanged. The recommended architecture is **NEXTJS_PRIMARY_PYTHON_BACKEND**: reuse the macro-terminal shell/SSE/news/storage/deployment path, expose governed Python research and data services, preserve Streamlit macro semantics and explicit-recording governance, and replace all mock market paths.\n\nCoverage uses the declared weighted gap-map rule (READY 1.0, PARTIAL 0.5, MIGRATION_REQUIRED 0.25, missing/provider/license blocks 0), so it measures reusable implementation coverage—not production readiness. Macro {handoff['macro_workspace_coverage_pct']}%; NQ {handoff['nq_workspace_coverage_pct']}%; Gold {handoff['gold_workspace_coverage_pct']}%; Silver {handoff['silver_workspace_coverage_pct']}%; WTI {handoff['wti_workspace_coverage_pct']}%; NG {handoff['ng_workspace_coverage_pct']}%; Calendar {handoff['calendar_workspace_coverage_pct']}%.\n\n## Evidence-backed boundaries\n\n- Streamlit supplies strong Korean macro cards, regime history/overlays, cached reads, freshness manifests, explicit provisional/weekly recording, and a local launcher. Its Release ZIP viewer is a useful fallback but is manual and not production auto-update.\n- The gold macro-terminal supplies the strongest final shell: Next.js routes, SSE, event/news normalization and dedupe, health, notifications, PGlite/PostgreSQL, Windows startup and deployment artifacts. Telegram news is a real credentialed path; the market sidebar is explicitly mock and rejected for production. Rule-based news direction is retained only for routing, explanation and prioritization until validated.\n- NQ contributes frozen governed macro/fundamental/driver/cross-asset/technical evidence plus provider-neutral technical and futures-options engines. Current technical data are stale; exact futures P&L is unsupported by the auxiliary continuous series.\n- Gold contributes macro/real-yield/DXY evidence but lacks the full asset stack. Silver and NG contain broad research and unvalidated trade/risk structures. WTI contains strong first-pass EIA/CFTC/curve evidence. These are versioned research artifacts, not autonomous production feeds.\n- All five futures-options identities are strict. ETF options are prohibited. Current chains and histories require CQG entitlement or CME/other licensed sources. The NG partial attempt contains no reliable chain and is rejected as data.\n- Calendar logic is fragmented across ALFRED, NQ earnings, NG catalysts/CFTC and rule-generated expiry. It needs official timestamp verification, one normalized service, holiday handling and an approved consensus source; consensus remains null otherwise.\n\n## Production and portability\n\nEvery current-state component must independently satisfy automatic update, portability, no manual file dependency, no personal absolute path and no embedded secret. The CSV audits record each condition. Secrets remain environment/session references only; no values are copied. Manual snapshots, operator-run scripts, the viewer ZIP, mock market data, and developer-specific snapshot path assumptions are migration items. Provider failure must degrade the affected module (for example, `권한 필요`) without failing the terminal.\n\n## Part 5B order\n\n1. Shared identity, provider-health, freshness/provenance and graceful-degradation contracts.\n2. Macro workspace and governed Python APIs, preserving explicit regime records.\n3. Common asset skeleton, chart registry and licensed actual-contract current feeds.\n4. Futures-options adapters and entitlement-aware empty states.\n5. Unified event service plus month/week/list UI and chart/event links.\n6. Scenario/forecast linkage placeholders only; calibration and numeric probabilities remain Part 6.\n\nPart 5B may begin from these contracts, but the listed provider/license and chart/calendar gaps remain blockers to production completion.\n"""
    (ROOT/"analysis/integration/PART5A_MULTI_BRANCH_DASHBOARD_AUDIT.md").parent.mkdir(parents=True,exist_ok=True)
    (ROOT/"analysis/integration/PART5A_MULTI_BRANCH_DASHBOARD_AUDIT.md").write_text(report,encoding="utf-8")

    tracked=[p for p in sorted(OUT.iterdir()) if p.name!="part5a_manifest.json"]
    tracked += [ROOT/"analysis/integration/PART5A_MULTI_BRANCH_DASHBOARD_AUDIT.md"]
    manifest={"part":"5A","as_of":AS_OF,"generator":"scripts/build_part5a_audit.py","source_branch_heads":handoff["branch_heads"],
              "outputs":[{"path":str(p.relative_to(ROOT)),"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"bytes":p.stat().st_size} for p in tracked]}
    (OUT/"part5a_manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")


if __name__ == "__main__":
    build()
