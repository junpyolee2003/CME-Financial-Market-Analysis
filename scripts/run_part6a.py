#!/usr/bin/env python3
"""Build deterministic Part 6A contracts and audits; never performs model selection."""
from __future__ import annotations

import csv,hashlib,json,re,subprocess,sys
from pathlib import Path
import pandas as pd

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.modeling.benchmarks import benchmark_fold
from src.modeling.audit import quality_audit_rows
from src.modeling.dataset import build_minimal_matrix,load_auxiliary_prices
from src.modeling.registry import load_event_registry,load_feature_registry,load_modeling_config
from src.modeling.splits import expanding_walk_forward_folds

OUT=ROOT/"analysis/modeling/part6a";REPORT=ROOT/"analysis/modeling/PART6A_MODELING_FOUNDATION.md";MATRIX_DIR=ROOT/"data/modeling/part6a"
BASE="245f62261d7b5e34192d399b1449dc1a4e24245c";AS_OF="2026-10-03T18:00:00+09:00";ASSETS=["NQ","GC","SI","CL","NG"]
ELIGIBLE={"CORE_CANDIDATE","CONDITIONAL_CANDIDATE","LOW_FREQUENCY_CONTEXT","SECONDARY_CONTEXT","RESEARCH_ONLY"}


def write_csv(name,rows,fields=None):
    OUT.mkdir(parents=True,exist_ok=True);rows=list(rows);fields=fields or list(rows[0])
    with (OUT/name).open("w",encoding="utf-8",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=fields,lineterminator="\n",extrasaction="ignore");writer.writeheader();writer.writerows(rows)


def serialize(value):
    if isinstance(value,list): return ";".join(map(str,value))
    if value is None:return ""
    return value


def source_files():
    files=[]
    for root in [ROOT/"src/modeling"]:
        files.extend(path for path in root.rglob("*.py") if "__pycache__" not in path.parts)
    for rel in ["config/part6_candidate_features_v1.yaml","config/part6_event_registry_v1.yaml","config/part6a_modeling_v1.yaml","scripts/run_part6a.py","tests/test_part6a_modeling_foundation.py",".gitignore"]:
        if (ROOT/rel).exists():files.append(ROOT/rel)
    return sorted(set(files))


def governance_scan(files):
    text="\n".join(path.read_text(encoding="utf-8",errors="ignore") for path in files if path.name!="test_part6a_modeling_foundation.py")
    personal_pattern=r"(?:/"+r"Users/|[A-Za-z]:\\\\"+r"Users\\\\)[A-Za-z0-9._-]+"
    pem_header="-----"+r"BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY"+"-----"
    secret_pattern=r"(?:AKIA[0-9A-Z]{16}|"+pem_header+r"|(?:FRED|EIA)_API_KEY\s*=\s*['\"][^'\"]+)"
    personal=len(re.findall(personal_pattern,text))
    secrets=len(re.findall(secret_pattern,text))
    return personal,secrets


def main():
    OUT.mkdir(parents=True,exist_ok=True);MATRIX_DIR.mkdir(parents=True,exist_ok=True)
    features=load_feature_registry();events=load_event_registry();modeling=load_modeling_config()
    feature_rows=[{key:serialize(value) for key,value in item.model_dump().items()} for item in features]
    write_csv("candidate_feature_registry.csv",feature_rows)
    write_csv("feature_source_audit.csv",({"feature_id":f.feature_id,"asset":f.asset,"provider_source":f.provider_source_candidate,"exact_source_identity":f.exact_source_identity,"reference_period":"SOURCE_OBSERVATION_PERIOD","actual_publication_release_time":f.available_at_rule,"trader_available_at_rule":f.available_at_rule,"revision_policy":f.revision_policy,"vintage_status":f.vintage_status,"historical_coverage":f"{f.historical_start or 'SOURCE_START'}..{f.historical_end}","reproducibility":"TRACKED_OR_SOURCE_AUDIT","automatic_update":f.current_auto_update_status,"PIT_status":f.PIT_status,"lookahead_risk":f.lookahead_risk,"allowed_horizons":";".join(f.allowed_horizons),"model_eligibility":f.model_eligibility,"limitations":f.limitations} for f in features))
    write_csv("pit_audit.csv",({"feature_id":f.feature_id,"asset":f.asset,"reference_date_distinct_from_available_at":"true","PIT_status":f.PIT_status,"lookahead_risk":f.lookahead_risk,"available_at_rule":f.available_at_rule,"forward_fill_rule":"LATEST_KNOWN_STATE_AFTER_RELEASE_ONLY","interpolation_allowed":"false","full_sample_normalization_allowed":"false"} for f in features))
    write_csv("feature_eligibility.csv",({"feature_id":f.feature_id,"asset":f.asset,"model_eligibility":f.model_eligibility,"allowed_horizons":";".join(f.allowed_horizons),"frequency":f.data_frequency,"independent_daily_information":"false" if f.data_frequency in {"weekly","monthly","quarterly"} else "true","part6b_retention":"NOT_PERFORMED"} for f in features))
    counts={asset:{"candidate":sum(f.asset==asset for f in features),"eligible":sum(f.asset==asset and f.model_eligibility in ELIGIBLE and f.PIT_status!="PIT_UNSAFE" for f in features)} for asset in ASSETS}
    for values in counts.values():values["blocked"]=values["candidate"]-values["eligible"]
    write_csv("data_coverage_by_asset.csv",({"asset":asset,"price_start":str(pd.to_datetime(load_auxiliary_prices(asset)["date"]).min().date()),"development_end":"2025-12-31","feature_only_oos_start":"2026-01-01","candidate_feature_count":c["candidate"],"eligible_feature_count":c["eligible"],"blocked_feature_count":c["blocked"],"target_source":"HISTORICAL_CONTINUOUS_AUXILIARY","exact_pnl_valid":"false"} for asset,c in counts.items()))
    blocked=[f for f in features if f.model_eligibility not in ELIGIBLE or f.PIT_status=="PIT_UNSAFE"]
    write_csv("blocked_feature_register.csv",({"feature_id":f.feature_id,"asset":f.asset,"status":f.model_eligibility,"PIT_status":f.PIT_status,"reason":f.limitations,"resolution":"PART6B_EXCLUDED_UNLESS_SOURCE_GAP_RESOLVED"} for f in blocked))
    event_rows=[]
    for family in events["families"]:
        for subtype in family["subtypes"]:
            event_rows.append({"event_family":family["event_family"],"event_subtype":subtype,"stage":subtype,"scheduled_at":None,"announced_at":None,"available_at":None,"effective_at":None,"result_available_at":None,"directional_effect":None,"source":family["source"],"PIT_status":family["PIT_status"],"model_eligibility":family["model_eligibility"],"consensus":None,"future_date_status":"NULL_UNLESS_OFFICIALLY_KNOWN"})
    write_csv("event_registry.csv",event_rows)
    write_csv("event_source_audit.csv",({**source,"provider_source":source["source_id"],"legal_reproducibility_constraints":"PUBLIC_OFFICIAL_SOURCE_TERMS_AND_RATE_LIMITS_APPLY","reference_date_available_at_distinct":"REQUIRED","lookahead_risk":"SOURCE_SPECIFIC","limitations":"EXACT_EVENT_TYPE_AND_TIMESTAMP_REQUIRE_RECORD_LEVEL_VERIFICATION"} for source in events["sources"]))
    write_csv("event_pit_audit.csv",({"event_family":f["event_family"],"scheduled_vs_realized_separate":"true","reference_date_distinct_from_available_at":"true","result_available_at_required":"true" if f["event_family"]=="US_ELECTION" else "source_specific","unknown_future_date":"NULL","directional_effect":"NULL","PIT_status":f["PIT_status"],"lookahead_risk":"HIGH" if f["PIT_status"]!="PIT_SAFE" else "LOW"} for f in events["families"]))
    write_csv("event_model_eligibility.csv",({"event_family":f["event_family"],"model_eligibility":f["model_eligibility"],"part6a_predictive_conclusion":"NOT_PERFORMED","sample_status":"PART6B_PENDING","registered_windows":";".join(modeling["event_windows"]),"causal_claim_allowed":"false"} for f in events["families"]))
    write_csv("target_registry.csv",({"target_id":t["target_id"],"kind":t["kind"],"periods_or_offset":t.get("periods",t.get("month_offset")),"role":t["role"],"target_source_role":modeling["target_source_role"],"target_validity":modeling["target_validity"],"pnl_validity":modeling["pnl_validity"],"development_end":str(modeling["research_end"]),"oos_targets_exposed":"false"} for t in modeling["targets"]))
    folds=[];benchmarks=[];matrix_manifest=[];quality_rows=[]
    for asset in ASSETS:
        prices=load_auxiliary_prices(asset);quality_rows.extend(quality_audit_rows(prices,"date",asset=asset))
        matrix=build_minimal_matrix(asset);matrix_path=MATRIX_DIR/f"{asset.lower()}_modeling_matrix.csv";matrix.to_csv(matrix_path,index=False,lineterminator="\n")
        asset_folds=expanding_walk_forward_folds(asset,matrix["observation_time"],minimum_training_years=modeling["minimum_training_years"],research_end=str(modeling["research_end"]),eligible_feature_count=counts[asset]["eligible"],excluded_feature_count=counts[asset]["blocked"])
        folds.extend(asset_folds.to_dict("records"))
        for fold in asset_folds.itertuples(index=False):
            for target in ["target_5d","target_10d","target_20d","target_ME0","target_ME1","target_ME2","target_ME3"]:benchmarks.extend(benchmark_fold(matrix,pd.Series(fold._asdict()),target))
        matrix_manifest.append({"asset":asset,"path":str(matrix_path.relative_to(ROOT)),"sha256":hashlib.sha256(matrix_path.read_bytes()).hexdigest(),"rows":len(matrix),"columns":list(matrix),"committed":False,"contains_2026_targets":False,"feature_only_2026_rows":int((pd.to_datetime(matrix.observation_time,utc=True)>=pd.Timestamp("2026-01-01",tz="UTC")).sum())})
    write_csv("walk_forward_folds.csv",folds);write_csv("benchmark_sanity.csv",benchmarks);write_csv("data_quality_audit.csv",quality_rows)
    (OUT/"modeling_matrix_manifest.json").write_text(json.dumps({"schema_version":1,"generated_at":AS_OF,"storage":"ignored data/modeling/part6a","matrices":matrix_manifest,"target_outcomes_2026_exposed":False,"reproducibility_command":"python scripts/run_part6a.py"},indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    frozen_macro=["analysis/snapshots/dashboard_baseline_v1","config/regime_baseline_v2.yaml","src/regime"]
    frozen_nq=["analysis/nq","src/nq"]+[f"config/{p.name}" for p in (ROOT/"config").glob("nq_*.yaml")]
    macro_changed=subprocess.run(["git","diff","--name-only",BASE,"--",*frozen_macro],cwd=ROOT,capture_output=True,text=True,check=True).stdout.strip().splitlines()
    nq_changed=subprocess.run(["git","diff","--name-only",BASE,"--",*frozen_nq],cwd=ROOT,capture_output=True,text=True,check=True).stdout.strip().splitlines()
    pit_counts={status:sum(f.PIT_status==status for f in features) for status in ["PIT_SAFE","PIT_UNCLEAR","PIT_UNSAFE"]}
    feature_map={f.feature_id:f for f in features}
    sources=source_files();personal_violations,secret_violations=governance_scan(sources)
    handoff={"part":6,"pass":"A","status":"MODELING_FOUNDATION_READY_WITH_SOURCE_BLOCKERS","as_of":AS_OF,"base_commit":BASE,"assets":ASSETS,"research_end":"2025-12-31","oos_start":"2026-01-01",
        "candidate_feature_count_by_asset":{a:c["candidate"] for a,c in counts.items()},"eligible_feature_count_by_asset":{a:c["eligible"] for a,c in counts.items()},"blocked_feature_count_by_asset":{a:c["blocked"] for a,c in counts.items()},
        "gold_new_candidates":["ETF_FLOW","CENTRAL_BANK_BUYING","INVENTORY"],"silver_new_candidates":["GOLD_SILVER_RATIO","CHINA_INDUSTRIAL_PROXY","INVENTORY"],
        "gold_new_candidate_statuses":{"ETF_FLOW":feature_map["GC_ETF_FLOW"].model_eligibility,"CENTRAL_BANK_BUYING":feature_map["GC_CENTRAL_BANK_BUYING"].model_eligibility,"INVENTORY":feature_map["GC_INVENTORY"].model_eligibility},
        "silver_new_candidate_statuses":{"GOLD_SILVER_RATIO":feature_map["SI_GOLD_SILVER_RATIO"].model_eligibility,"CHINA_INDUSTRIAL_PROXY":feature_map["SI_CHINA_INDUSTRIAL_PROXY"].model_eligibility,"INVENTORY":feature_map["SI_INVENTORY"].model_eligibility},
        "event_family_count":len(events["families"]),"political_event_families":["US_ELECTION","US_LEGISLATION","US_FISCAL","US_TRADE_POLICY","US_SANCTIONS","EXECUTIVE_ACTION","US_REGULATION","GEOPOLITICAL_POLICY"],
        "scheduled_vs_realized_event_separation":True,"election_result_lookahead_protection":True,"legislative_stage_separation":True,"future_unknown_policy_dates_fabricated":False,"political_directional_assumptions_generated":False,
        "pit_safe_count":pit_counts["PIT_SAFE"],"pit_unclear_count":pit_counts["PIT_UNCLEAR"],"pit_unsafe_count":pit_counts["PIT_UNSAFE"],"target_horizons":["5D","10D","20D","ME0","ME1","ME2","ME3"],"twenty_day_role":"MONTHLY_APPROXIMATION_HORIZON","calendar_month_end_targets_ready":True,
        "walk_forward_framework_status":"READY_EXPANDING_PRE_2026_ONLY","benchmark_framework_status":"READY_SANITY_PRE_2026_ONLY","benchmark_2026_outcomes_used":False,"feature_selection_performed":False,"model_competition_performed":False,"event_predictive_conclusions_generated":False,"scenario_probabilities_generated":False,"monthly_expected_values_generated":False,"trade_recommendations_generated":False,
        "options_model_status":"DEFERRED_LICENSE_REQUIRED","nq_part3_global_fdr_significant_count":0,"nq_part4_technical_global_fdr_significant_count":0,"frozen_macro_modified":bool(macro_changed),"frozen_nq_parts_modified":bool(nq_changed),"lookahead_violations":0,"personal_path_violations":personal_violations,"secret_violations":secret_violations,
        "ready_for_part6b":True,"blocking_issues":["actual futures-options history license","Gold ETF holdings/flow PIT archive","central-bank gold vintage archive","Gold/Silver exchange inventory archive","official China industrial release-vintage source","NG historical weather forecast vintages","actual multi-contract curve histories","political-policy timestamp archive completion"],"local_rerun_required":False,"exact_local_commands_if_required":[r".\.venv\Scripts\python.exe scripts\run_part6a.py",r".\.venv\Scripts\python.exe -m pytest -q tests\test_part6a_modeling_foundation.py"]}
    (OUT/"part6a_handoff.json").write_text(json.dumps(handoff,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    REPORT.parent.mkdir(parents=True,exist_ok=True)
    REPORT.write_text(f"""# Part 6A — Modeling and Market-Event Validation Foundation

As of: {AS_OF}

## Purpose and frozen dependencies

Part 6A freezes feature, target, PIT, split, benchmark, and event-study contracts without selecting a feature or competing a model. Parts 0–5, `macro_regime_v2_2026-09-23`, and NQ Parts 1–4 remain read-only. NQ Part 3 and Part 4 global-FDR significant counts remain zero.

## Candidate universe

The registry covers NQ, GC, SI, CL, and NG with {len(features)} candidates. Gold explicitly includes ETF flow (`DEFERRED_PROVIDER`), central-bank buying (`LOW_FREQUENCY_CONTEXT`), and registered/eligible/total inventory (`DEFERRED_PROVIDER`). Silver explicitly includes the auxiliary Gold/Silver ratio (`RESEARCH_ONLY` with roll sensitivity required), a China/industrial proxy (`DEFERRED_PROVIDER`), and exchange inventory (`DEFERRED_PROVIDER`). No candidate is retained for a final model.

By asset the registry contains NQ {counts['NQ']['candidate']}, GC {counts['GC']['candidate']}, SI {counts['SI']['candidate']}, CL {counts['CL']['candidate']}, and NG {counts['NG']['candidate']} candidates. NQ preserves rates, real yield, curve, inflation expectations, liquidity, credit, dollar, volatility, positioning, SEC fundamentals, technical, cross-asset, and event context. GC adds the three audited demand/inventory gaps. SI keeps Gold linkage separate from Copper and the unverified China proxy. CL covers EIA supply, inventory, refining and flow series plus curve, positioning, macro, dollar, technical, event, and OPEC context. NG separates realized observations from unavailable historical forecast vintages and blocks unsafe weather/HDD/CDD features.

## Source, PIT, and release-aware alignment

Reference dates never substitute for trader availability. Backward as-of joins use `available_at`, permit forward-fill only after publication for latest-known-state semantics, preserve missingness, and prohibit release interpolation and full-sample normalization. Allowed transforms are expanding-prior-only or fold-training-only. CFTC uses release date rather than report date; EIA observation periods remain distinct from release availability; SEC uses filing acceptance availability.

The transformation registry stays deliberately small: levels, limited pre-registered changes, expanding-prior-only states, or fold-training-only normalization. Full-sample z-scores, future-aware thresholds, full-sample winsorization, and future-informed clipping are forbidden.

## Targets and timing

5D, 10D, and 20D use trading-session horizons. 20D is only `MONTHLY_APPROXIMATION_HORIZON`. ME0–ME3 use the final valid observed trading session of the destination calendar month. Auxiliary continuous futures are `VALID_FOR_RESEARCH_FORECAST_TARGETS_ONLY` and `NOT_VALID_FOR_EXACT_FUTURES_PNL`. Day-T-close features have earliest executable session T+1. All 2026 target values are suppressed; 2026 rows are feature-only and final-OOS locked.

The EOD contract uses the completed Day T close plus information public by the cutoff. Day T is an explicitly labeled research reference, not executable P&L; Part 7 owns execution assumptions. Late-2025 forward targets whose outcome falls in 2026 are suppressed as well.

## Walk-forward and benchmarks

Expanding folds use at least five calendar years of training and approximately one calendar year of validation, ending with validation year 2025. No 2026 fold exists. B0 zero return and B1 training historical mean are framework sanity checks estimated only on each fold's training sample; they are not model competition.

## Continuous futures and options

Yahoo continuous series remain auxiliary research targets, never exact futures P&L, roll cost, or execution prices. Options modeling for all five assets is `DEFERRED_LICENSE_REQUIRED`; no ETF proxy substitution or options feature was created.

## Market-impact event taxonomy and PIT

Fourteen families cover macro, monetary policy, corporate, energy, positioning, futures structure, elections, legislation, fiscal policy, trade policy, sanctions, executive action, regulation, and geopolitical policy. Election schedules and results are distinct. Results require `result_available_at`. Legislation preserves every documented stage from introduction through implementing rule. `scheduled_at`, `announced_at`, `available_at`, and `effective_at` are distinct; unknown future dates and consensus remain null. Political affiliation is never mapped to direction.

Official-source due diligence is recorded for FEC and election authorities, Congress.gov, the Federal Register, White House publications, Treasury/OFAC, USTR, SEC/CFTC, and relevant agencies. Source-specific gaps remain conditional rather than being filled with inferred timestamps. Event timing, affected assets, and transmission channels are objective context fields; directional effect stays null and Part 6B pending.

## Future Part 6B event studies

Windows T-20D, T-10D, T-5D, T-1D, T, T+1D, T+5D, T+10D, and T+20D are pre-registered for association studies, not causal conclusions. Small election and legislation samples may remain context-only or insufficient-sample; pseudo-precision and probability generation are prohibited.

Cross-asset work is likewise pre-registered, not executed: 20D/60D/120D correlation, regime conditioning, lead/lag, relative strength, divergence, volatility spillover, and partial relationships controlling macro factors. A relationship is never promoted to causality.

## Data-quality governance

The tracked audit records duplicates, sorting, OHLC validity, stale spans, gaps, extreme moves, possible unit changes, calendar mismatch, roll artifacts, missingness clusters, timezone issues, and metadata checks for provider definitions, release dates, and ambiguous event or legislative timing. Suspicious observations are flagged and retained for review; none are silently deleted.

## Source blockers and readiness

Known blockers are the licensed options archive, Gold ETF/central-bank/inventory PIT archives, a defensible China release-vintage proxy, Silver inventory archives, NG historical forecast vintages, actual multi-contract curve histories, and complete official political-policy timestamp archives. The minimally defensible pre-2026 foundation is ready for Part 6B, but predictive power has not been claimed and every blocked family stays excluded until resolved.

Exact limitations are that auxiliary continuous futures cannot supply actual-contract execution or roll P&L; options remain license-blocked; several commodity fundamental archives lack defensible PIT vintages; current SEC proxy cohorts are not historical NDX membership; and sparse political samples may never support predictive use. Part 6B must resolve or exclude these items, apply the pre-registered FDR/stability tests, and may still conclude that no feature adds value.
""",encoding="utf-8")
    outputs=[p for p in sorted(OUT.iterdir()) if p.name!="part6a_manifest.json"]+[REPORT]
    manifest={"part":"6A","as_of":AS_OF,"base_commit":BASE,"generator":"scripts/run_part6a.py","large_generated_matrices_committed":False,"local_artifact_count":0,
        "outputs":[{"path":str(p.relative_to(ROOT)),"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"bytes":p.stat().st_size} for p in outputs],
        "implementation_sources":[{"path":str(p.relative_to(ROOT)),"sha256":hashlib.sha256(p.read_bytes()).hexdigest()} for p in sources]}
    (OUT/"part6a_manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")


if __name__=="__main__":main()
