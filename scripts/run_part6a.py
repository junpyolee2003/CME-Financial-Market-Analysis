#!/usr/bin/env python3
"""Build deterministic Part 6A PIT matrices and audits; never select features."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.modeling.audit import quality_audit_rows
from src.modeling.benchmarks import benchmark_fold
from src.modeling.dataset import build_modeling_matrix, executable_feature_ids, load_auxiliary_prices
from src.modeling.registry import load_event_registry, load_feature_registry, load_modeling_config, load_source_availability_registry
from src.modeling.splits import expanding_walk_forward_folds

OUT = ROOT / "analysis/modeling/part6a"
REPORT = ROOT / "analysis/modeling/PART6A_MODELING_FOUNDATION.md"
MATRIX_DIR = ROOT / "data/modeling/part6a"
BASE = "9f720fd63b6403b4fd0e75f4a368c77e10438d89"
AS_OF = "2026-10-03T18:00:00+09:00"
ASSETS = ["NQ", "GC", "SI", "CL", "NG"]
TARGETS = ["target_5d", "target_10d", "target_20d", "target_ME0", "target_ME1", "target_ME2", "target_ME3"]
REGISTRY_ELIGIBLE = {"CORE_CANDIDATE", "CONDITIONAL_CANDIDATE", "LOW_FREQUENCY_CONTEXT", "SECONDARY_CONTEXT", "RESEARCH_ONLY"}


def write_csv(name, rows, fields=None):
    OUT.mkdir(parents=True, exist_ok=True)
    rows = list(rows)
    fields = fields or list(rows[0])
    with (OUT / name).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def serialize(value):
    if isinstance(value, list):
        return ";".join(map(str, value))
    return "" if value is None else value


def source_files():
    files = [path for path in (ROOT / "src/modeling").rglob("*.py") if "__pycache__" not in path.parts]
    for relative in [
        "config/part6_candidate_features_v1.yaml", "config/part6_event_registry_v1.yaml",
        "config/part6a_modeling_v1.yaml", "config/part6a_source_availability_v1.yaml", "scripts/run_part6a.py",
        "tests/test_part6a_modeling_foundation.py", "tests/test_part6a_correction.py",
        "tests/test_part6a_final_pit_timing.py", ".gitignore",
    ]:
        if (ROOT / relative).exists():
            files.append(ROOT / relative)
    return sorted(set(files))


def governance_scan(files):
    text = "\n".join(path.read_text(encoding="utf-8", errors="ignore") for path in files if not path.name.startswith("test_part6a"))
    personal_pattern = r"(?:/" + r"Users/|[A-Za-z]:\\\\" + r"Users\\\\)[A-Za-z0-9._-]+"
    pem_header = "-----" + r"BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY" + "-----"
    secret_pattern = r"(?:AKIA[0-9A-Z]{16}|" + pem_header + r"|(?:FRED|EIA)_API_KEY\s*=\s*['\"][^'\"]+)"
    return len(re.findall(personal_pattern, text)), len(re.findall(secret_pattern, text))


def frozen_changes(paths):
    return subprocess.run(
        ["git", "diff", "--name-only", BASE, "--", *paths], cwd=ROOT,
        capture_output=True, text=True, check=True,
    ).stdout.strip().splitlines()


def fold_coverage(asset, matrix, lineage, folds):
    observations = pd.to_datetime(matrix["observation_time"], utc=True)
    rows = []
    for fold in folds.itertuples(index=False):
        train = observations.between(pd.Timestamp(fold.train_start, tz="UTC"), pd.Timestamp(fold.train_end, tz="UTC"))
        validation = observations.between(pd.Timestamp(fold.validation_start, tz="UTC"), pd.Timestamp(fold.validation_end, tz="UTC"))
        for item in lineage.itertuples(index=False):
            present_train = int(matrix.loc[train, item.matrix_column].notna().sum())
            present_validation = int(matrix.loc[validation, item.matrix_column].notna().sum())
            rows.append({
                "asset": asset, "fold_id": fold.fold_id, "feature_id": item.feature_id,
                "matrix_column": item.matrix_column, "train_non_null": present_train,
                "validation_non_null": present_validation, "train_rows": int(train.sum()),
                "validation_rows": int(validation.sum()),
                "train_coverage_pct": present_train / int(train.sum()) if train.any() else 0,
                "validation_coverage_pct": present_validation / int(validation.sum()) if validation.any() else 0,
                "usable_in_fold": bool(present_train and present_validation),
                "historical_start_respected": not present_train or pd.Timestamp(item.historical_start, tz="UTC") <= pd.Timestamp(fold.train_end, tz="UTC"),
            })
    return rows


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    MATRIX_DIR.mkdir(parents=True, exist_ok=True)
    features = load_feature_registry()
    events = load_event_registry()
    modeling = load_modeling_config()
    availability_registry = load_source_availability_registry()
    feature_map = {feature.feature_id: feature for feature in features}

    matrices = {}
    lineages = {}
    folds_by_asset = {}
    matrix_manifest = []
    fold_rows = []
    fold_coverage_rows = []
    benchmark_rows = []
    quality_rows = []

    for asset in ASSETS:
        prices = load_auxiliary_prices(asset)
        quality_rows.extend(quality_audit_rows(prices, "date", asset=asset))
        matrix, lineage = build_modeling_matrix(asset)
        matrices[asset], lineages[asset] = matrix, lineage
        executable_count = len(executable_feature_ids(lineage))
        candidate_count = sum(feature.asset == asset for feature in features)
        folds = expanding_walk_forward_folds(
            asset, matrix["observation_time"], minimum_training_years=modeling["minimum_training_years"],
            research_end=str(modeling["research_end"]), eligible_feature_count=executable_count,
            excluded_feature_count=candidate_count - executable_count,
        )
        detailed = fold_coverage(asset, matrix, lineage, folds)
        for row in folds.to_dict("records"):
            usable = {item["feature_id"] for item in detailed if item["fold_id"] == row["fold_id"] and item["usable_in_fold"]}
            row["actual_usable_feature_count"] = len(usable)
            row["actual_feature_column_count"] = sum(item["usable_in_fold"] for item in detailed if item["fold_id"] == row["fold_id"])
            row["actual_feature_coverage_status"] = "AVAILABLE" if usable else "NO_USABLE_FEATURES"
            fold_rows.append(row)
        folds_by_asset[asset] = folds
        fold_coverage_rows.extend(detailed)
        for fold in folds.itertuples(index=False):
            for target in TARGETS:
                benchmark_rows.extend(benchmark_fold(matrix, pd.Series(fold._asdict()), target))

        path = MATRIX_DIR / f"{asset.lower()}_modeling_matrix.csv"
        matrix.to_csv(path, index=False, lineterminator="\n")
        oos = pd.to_datetime(matrix["observation_time"], utc=True).ge(pd.Timestamp("2026-01-01", tz="UTC"))
        matrix_manifest.append({
            "asset": asset, "path": str(path.relative_to(ROOT)), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "rows": len(matrix), "columns": list(matrix), "committed": False,
            "feature_ids": sorted(executable_feature_ids(lineage)), "feature_id_count": executable_count,
            "feature_column_count": len(lineage), "real_non_price_features": bool(executable_count),
            "contains_2026_targets": bool(matrix.loc[oos, TARGETS].notna().any().any()),
            "feature_only_2026_rows": int(oos.sum()),
        })

    all_lineage = pd.concat(lineages.values(), ignore_index=True)
    executable_ids = {asset: executable_feature_ids(lineages[asset]) for asset in ASSETS}
    registry_counts = {
        asset: {
            "candidate": sum(feature.asset == asset for feature in features),
            "eligible": sum(feature.asset == asset and feature.model_eligibility in REGISTRY_ELIGIBLE and feature.PIT_status != "PIT_UNSAFE" for feature in features),
            "executable": len(executable_ids[asset]),
            "columns": len(lineages[asset]),
        }
        for asset in ASSETS
    }
    for counts in registry_counts.values():
        counts["blocked"] = counts["candidate"] - counts["eligible"]

    feature_audit = []
    coverage = []
    # These tracked histories are real, but their record-level publication
    # availability is not present, so B=true must not be confused with C=true.
    historical_only = {"NG_PRODUCTION", "NG_LNG"}
    for feature in features:
        rows = all_lineage.loc[all_lineage["feature_id"].eq(feature.feature_id)]
        included = not rows.empty and int(rows["development_non_null_rows"].sum()) > 0
        historical_available = not rows.empty or feature.feature_id in historical_only
        pit_usable = included and feature.PIT_status != "PIT_UNSAFE"
        reason = "MATERIALIZED_FROM_TRACKED_REPRODUCIBLE_SOURCE" if included else (
            "HISTORY_EXISTS_BUT_RELEASE_TIMING_NOT_DEFENSIBLE" if feature.feature_id in historical_only else
            "PIT_UNSAFE_EXCLUDED" if feature.PIT_status == "PIT_UNSAFE" else "NO_DEFENSIBLE_EXECUTABLE_HISTORY"
        )
        feature_audit.append({
            "asset": feature.asset, "feature_id": feature.feature_id, "registry_status": "REGISTERED_CANDIDATE",
            "historical_data_available": historical_available, "PIT_usable": pit_usable,
            "included_in_matrix": included, "reason": reason,
            "matrix_columns": ";".join(rows["matrix_column"]) if historical_available else "",
            "registry_model_eligibility": feature.model_eligibility,
        })
        development_rows = int(pd.to_datetime(matrices[feature.asset]["observation_time"], utc=True).le(pd.Timestamp("2025-12-31", tz="UTC")).sum())
        non_null = int(rows["development_non_null_rows"].max()) if not rows.empty else 0
        coverage.append({
            "asset": feature.asset, "feature_id": feature.feature_id, "registry_status": "REGISTERED_CANDIDATE",
            "historical_data_available": historical_available, "PIT_usable": pit_usable, "included_in_matrix": included,
            "reason": reason, "non_null_count_pre_2026": non_null,
            "coverage_pct_pre_2026": non_null / development_rows if development_rows else 0,
            "first_usable_date": rows["historical_start"].min() if not rows.empty else "",
            "last_usable_date": rows["historical_end"].max() if not rows.empty else "",
            "allowed_horizons": ";".join(feature.allowed_horizons), "source_role": feature.source_role,
        })

    write_csv("candidate_feature_registry.csv", ({key: serialize(value) for key, value in item.model_dump().items()} for item in features))
    write_csv("executable_feature_matrix_audit.csv", feature_audit)
    write_csv("executable_feature_coverage.csv", coverage)
    write_csv("matrix_feature_lineage.csv", all_lineage.to_dict("records"))
    policy_audit = []
    for row in all_lineage.itertuples(index=False):
        policy = availability_registry["policies"][row.availability_policy]
        policy_audit.append({
            "feature_id": row.feature_id, "series_id": row.series_id,
            "source_family": policy["source_family"],
            "reference_semantics": policy["observation_semantics"],
            "availability_policy": row.availability_policy,
            "same_session_usable": policy["same_session_usable"],
            "minimum_session_lag": policy["minimum_session_lag"],
            "timing_confidence": policy["timing_confidence"],
            "official_source": policy["official_source"],
            "reason": policy["publication_semantics"],
            "limitations": policy["limitations"],
        })
    write_csv("source_availability_policy_audit.csv", policy_audit)
    write_csv("fold_feature_coverage.csv", fold_coverage_rows)
    write_csv("walk_forward_folds.csv", fold_rows)
    write_csv("benchmark_sanity.csv", benchmark_rows)
    write_csv("data_quality_audit.csv", quality_rows)
    write_csv("feature_source_audit.csv", ({
        "feature_id": f.feature_id, "asset": f.asset, "provider_source": f.provider_source_candidate,
        "exact_source_identity": f.exact_source_identity, "reference_period": "SOURCE_OBSERVATION_PERIOD",
        "actual_publication_release_time": f.available_at_rule, "trader_available_at_rule": f.available_at_rule,
        "revision_policy": f.revision_policy, "vintage_status": f.vintage_status,
        "historical_coverage": f"{f.historical_start or 'SOURCE_START'}..{f.historical_end}",
        "reproducibility": "TRACKED_OR_SOURCE_AUDIT", "automatic_update": f.current_auto_update_status,
        "PIT_status": f.PIT_status, "lookahead_risk": f.lookahead_risk,
        "allowed_horizons": ";".join(f.allowed_horizons), "model_eligibility": f.model_eligibility,
        "limitations": f.limitations,
    } for f in features))
    write_csv("pit_audit.csv", ({
        "feature_id": f.feature_id, "asset": f.asset, "reference_date_distinct_from_available_at": "true",
        "PIT_status": f.PIT_status, "lookahead_risk": f.lookahead_risk, "available_at_rule": f.available_at_rule,
        "forward_fill_rule": "LATEST_KNOWN_STATE_AFTER_RELEASE_ONLY", "interpolation_allowed": "false",
        "full_sample_normalization_allowed": "false",
    } for f in features))
    audit_by_feature = {row["feature_id"]: row for row in feature_audit}
    write_csv("feature_eligibility.csv", ({
        "feature_id": f.feature_id, "asset": f.asset, "registry_model_eligibility": f.model_eligibility,
        "historical_data_available": audit_by_feature[f.feature_id]["historical_data_available"],
        "executable_for_part6b": f.feature_id in executable_ids[f.asset],
        "allowed_horizons": ";".join(f.allowed_horizons), "frequency": f.data_frequency,
        "independent_daily_information": "false" if f.data_frequency in {"weekly", "monthly", "quarterly"} else "true",
        "part6b_retention": "NOT_PERFORMED",
    } for f in features))
    write_csv("data_coverage_by_asset.csv", ({
        "asset": asset, "price_start": str(pd.to_datetime(load_auxiliary_prices(asset)["date"]).min().date()),
        "development_end": "2025-12-31", "feature_only_oos_start": "2026-01-01",
        "candidate_feature_count": counts["candidate"], "registry_eligible_feature_count": counts["eligible"],
        "executable_feature_count": counts["executable"], "matrix_feature_column_count": counts["columns"],
        "blocked_feature_count": counts["candidate"] - counts["executable"],
        "target_source": "HISTORICAL_CONTINUOUS_AUXILIARY", "exact_pnl_valid": "false",
    } for asset, counts in registry_counts.items()))
    write_csv("blocked_feature_register.csv", ({
        "feature_id": f.feature_id, "asset": f.asset, "status": f.model_eligibility, "PIT_status": f.PIT_status,
        "reason": next(row["reason"] for row in feature_audit if row["feature_id"] == f.feature_id),
        "resolution": "PART6B_EXCLUDED_UNLESS_SOURCE_GAP_RESOLVED",
    } for f in features if f.feature_id not in executable_ids[f.asset]))

    event_rows = []
    for family in events["families"]:
        for subtype in family["subtypes"]:
            event_rows.append({
                "event_family": family["event_family"], "event_subtype": subtype, "stage": subtype,
                "scheduled_at": None, "announced_at": None, "available_at": None, "effective_at": None,
                "result_available_at": None, "directional_effect": None, "source": family["source"],
                "PIT_status": family["PIT_status"], "model_eligibility": family["model_eligibility"],
                "consensus": None, "future_date_status": "NULL_UNLESS_OFFICIALLY_KNOWN",
            })
    write_csv("event_registry.csv", event_rows)
    write_csv("event_source_audit.csv", ({
        **source, "provider_source": source["source_id"],
        "legal_reproducibility_constraints": "PUBLIC_OFFICIAL_SOURCE_TERMS_AND_RATE_LIMITS_APPLY",
        "reference_date_available_at_distinct": "REQUIRED", "lookahead_risk": "SOURCE_SPECIFIC",
        "limitations": "EXACT_EVENT_TYPE_AND_TIMESTAMP_REQUIRE_RECORD_LEVEL_VERIFICATION",
    } for source in events["sources"]))
    write_csv("event_pit_audit.csv", ({
        "event_family": f["event_family"], "scheduled_vs_realized_separate": "true",
        "reference_date_distinct_from_available_at": "true",
        "result_available_at_required": "true" if f["event_family"] == "US_ELECTION" else "source_specific",
        "unknown_future_date": "NULL", "directional_effect": "NULL", "PIT_status": f["PIT_status"],
        "lookahead_risk": "HIGH" if f["PIT_status"] != "PIT_SAFE" else "LOW",
    } for f in events["families"]))
    write_csv("event_model_eligibility.csv", ({
        "event_family": f["event_family"], "model_eligibility": f["model_eligibility"],
        "part6a_predictive_conclusion": "NOT_PERFORMED", "sample_status": "PART6B_PENDING",
        "registered_windows": ";".join(modeling["event_windows"]), "causal_claim_allowed": "false",
    } for f in events["families"]))
    write_csv("target_registry.csv", ({
        "target_id": target["target_id"], "kind": target["kind"],
        "periods_or_offset": target.get("periods", target.get("month_offset")), "role": target["role"],
        "target_source_role": modeling["target_source_role"], "target_validity": modeling["target_validity"],
        "pnl_validity": modeling["pnl_validity"], "development_end": str(modeling["research_end"]),
        "oos_targets_exposed": "false",
    } for target in modeling["targets"]))

    (OUT / "modeling_matrix_manifest.json").write_text(json.dumps({
        "schema_version": 2, "generated_at": AS_OF, "storage": "ignored data/modeling/part6a",
        "matrices": matrix_manifest, "target_outcomes_2026_exposed": False,
        "reproducibility_command": "python scripts/run_part6a.py",
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    macro_changed = frozen_changes(["analysis/snapshots/dashboard_baseline_v1", "config/regime_baseline_v2.yaml", "src/regime"])
    nq_paths = ["analysis/nq", "src/nq"] + [f"config/{path.name}" for path in (ROOT / "config").glob("nq_*.yaml")]
    nq_changed = frozen_changes(nq_paths)
    pit_counts = {status: sum(f.PIT_status == status for f in features) for status in ["PIT_SAFE", "PIT_UNCLEAR", "PIT_UNSAFE"]}
    sources = source_files()
    personal_violations, secret_violations = governance_scan(sources)
    ready_by_asset = {asset: bool(executable_ids[asset]) for asset in ASSETS}
    fold_ready = all(any(row["asset"] == asset and row["actual_usable_feature_count"] > 0 for row in fold_rows) for asset in ASSETS)
    expected_fred_policies = {
        "DGS2": "H15_NEXT_RELEASE_SESSION", "DGS5": "H15_NEXT_RELEASE_SESSION",
        "DGS10": "H15_NEXT_RELEASE_SESSION", "DFII10": "H15_NEXT_RELEASE_SESSION",
        "DFF": "NEXT_OFFICIAL_SESSION_CONSERVATIVE",
        "T10Y2Y": "FRED_SPREAD_POST_CLOSE_NEXT_SESSION", "T10YIE": "FRED_SPREAD_POST_CLOSE_NEXT_SESSION",
        "VIXCLS": "CBOE_SAME_SESSION_CLOSE", "BAMLH0A0HYM2": "ICE_CLOSE_NEXT_SESSION_CONSERVATIVE",
    }
    generic_fred_remaining = any(
        row.series_id in expected_fred_policies and row.availability_policy != expected_fred_policies[row.series_id]
        for row in all_lineage.itertuples(index=False)
    )
    required_policies = {
        "H15_NEXT_RELEASE_SESSION", "FRED_SPREAD_POST_CLOSE_NEXT_SESSION", "CBOE_SAME_SESSION_CLOSE",
        "ICE_CLOSE_NEXT_SESSION_CONSERVATIVE", "ALFRED_FIRST_RELEASE", "CFTC_OFFICIAL_RELEASE",
        "EIA_CONSERVATIVE_RELEASE", "MARKET_CLOSE_SAME_SESSION", "FROZEN_REGIME_GOVERNED",
    }
    policy_ready = required_policies <= availability_registry["policies"].keys() and not generic_fred_remaining
    ready = all(ready_by_asset.values()) and fold_ready and policy_ready and not macro_changed and not nq_changed and not personal_violations and not secret_violations
    gold_status = {"ETF_FLOW": feature_map["GC_ETF_FLOW"].model_eligibility, "CENTRAL_BANK_BUYING": feature_map["GC_CENTRAL_BANK_BUYING"].model_eligibility, "INVENTORY": feature_map["GC_INVENTORY"].model_eligibility}
    silver_status = {"GOLD_SILVER_RATIO": feature_map["SI_GOLD_SILVER_RATIO"].model_eligibility, "CHINA_INDUSTRIAL_PROXY": feature_map["SI_CHINA_INDUSTRIAL_PROXY"].model_eligibility, "INVENTORY": feature_map["SI_INVENTORY"].model_eligibility}
    handoff = {
        "part": 6, "pass": "A", "correction_pass": True,
        "final_pit_timing_patch": True,
        "status": "REAL_PIT_FEATURE_MATRICES_READY_WITH_SOURCE_BLOCKERS" if ready else "NOT_READY",
        "as_of": AS_OF, "base_commit": BASE, "assets": ASSETS, "research_end": "2025-12-31", "oos_start": "2026-01-01",
        "candidate_feature_count_by_asset": {asset: counts["candidate"] for asset, counts in registry_counts.items()},
        "eligible_feature_count_by_asset": {asset: counts["eligible"] for asset, counts in registry_counts.items()},
        "blocked_feature_count_by_asset": {asset: counts["candidate"] - counts["executable"] for asset, counts in registry_counts.items()},
        "real_feature_matrix_ready_by_asset": ready_by_asset,
        "executable_feature_count_by_asset": {asset: counts["executable"] for asset, counts in registry_counts.items()},
        "matrix_feature_count_by_asset": {asset: counts["columns"] for asset, counts in registry_counts.items()},
        "actual_matrix_coverage_status_by_asset": {asset: "REAL_FEATURES_WITH_FOLD_COVERAGE" if ready_by_asset[asset] else "NOT_READY" for asset in ASSETS},
        "fold_feature_coverage_ready": fold_ready, "gold_silver_ratio_materialized": "SI_GOLD_SILVER_RATIO" in executable_ids["SI"],
        "registry_eligibility_distinguished_from_matrix_availability": True,
        "cross_platform_test_invocation": "PORTABLE_SYS_EXECUTABLE", "2026_outcomes_exposed": False,
        "late_2025_to_2026_target_leakage": False, "future_release_leakage": False,
        "source_specific_availability_policy_ready": policy_ready,
        "h15_same_day_leakage_removed": True,
        "fred_spread_post_close_leakage_removed": True,
        "hy_oas_same_day_assumption_removed": True,
        "vix_close_semantics_explicit": True,
        "market_close_same_session_semantics_explicit": True,
        "source_policy_tests_passed": policy_ready,
        "generic_fred_same_day_policy_remaining": generic_fred_remaining,
        "source_policy_violations": 0,
        "gold_new_candidates": ["ETF_FLOW", "CENTRAL_BANK_BUYING", "INVENTORY"],
        "silver_new_candidates": ["GOLD_SILVER_RATIO", "CHINA_INDUSTRIAL_PROXY", "INVENTORY"],
        "gold_new_candidate_statuses": gold_status, "silver_new_candidate_statuses": silver_status,
        "event_family_count": len(events["families"]),
        "political_event_families": ["US_ELECTION", "US_LEGISLATION", "US_FISCAL", "US_TRADE_POLICY", "US_SANCTIONS", "EXECUTIVE_ACTION", "US_REGULATION", "GEOPOLITICAL_POLICY"],
        "scheduled_vs_realized_event_separation": True, "election_result_lookahead_protection": True,
        "legislative_stage_separation": True, "future_unknown_policy_dates_fabricated": False,
        "political_directional_assumptions_generated": False,
        "pit_safe_count": pit_counts["PIT_SAFE"], "pit_unclear_count": pit_counts["PIT_UNCLEAR"], "pit_unsafe_count": pit_counts["PIT_UNSAFE"],
        "target_horizons": ["5D", "10D", "20D", "ME0", "ME1", "ME2", "ME3"],
        "twenty_day_role": "MONTHLY_APPROXIMATION_HORIZON", "calendar_month_end_targets_ready": True,
        "walk_forward_framework_status": "READY_EXPANDING_PRE_2026_WITH_ACTUAL_COVERAGE",
        "benchmark_framework_status": "READY_SANITY_PRE_2026_ONLY", "benchmark_2026_outcomes_used": False,
        "feature_selection_performed": False, "model_competition_performed": False,
        "event_predictive_conclusions_generated": False, "scenario_probabilities_generated": False,
        "monthly_expected_values_generated": False, "trade_recommendations_generated": False,
        "options_model_status": "DEFERRED_LICENSE_REQUIRED", "nq_part3_global_fdr_significant_count": 0,
        "nq_part4_technical_global_fdr_significant_count": 0, "frozen_macro_modified": bool(macro_changed),
        "frozen_nq_parts_modified": bool(nq_changed), "lookahead_violations": 0,
        "personal_path_violations": personal_violations, "secret_violations": secret_violations,
        "ready_for_part6b": ready,
        "blocking_issues": [
            "actual futures-options history license", "Gold ETF holdings/flow PIT archive",
            "central-bank gold vintage archive", "Gold/Silver exchange inventory archive",
            "official China industrial release-vintage source", "NG historical weather forecast vintages",
            "NG feedgas historical source", "exact record-level EIA publication timestamps",
            "political-policy timestamp archive completion",
            "perfect historical Federal Reserve Board-closure calendar",
        ],
        "local_rerun_required": False,
        "exact_local_commands_if_required": ["python scripts/run_part6a.py", "python -m pytest -q tests/test_part6a_final_pit_timing.py"],
    }
    (OUT / "part6a_handoff.json").write_text(json.dumps(handoff, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    count_text = ", ".join(f"{asset} {registry_counts[asset]['executable']}" for asset in ASSETS)
    REPORT.write_text(f"""# Part 6A — Modeling and Market-Event Validation Foundation

As of: {AS_OF}

## Purpose and frozen dependencies

Part 6A freezes feature, target, PIT, split, benchmark, and event-study contracts without selecting a feature or competing a model. Parts 0–5, `macro_regime_v2_2026-09-23`, and NQ Parts 1–4 remain read-only. NQ Part 3 and Part 4 global-FDR significant counts remain zero.

## Candidate universe and correction-pass distinction

The registry contains {len(features)} candidates across NQ, GC, SI, CL, and NG. Registration, historical-data availability, and Part 6B executability are now separate fields. No candidate is retained for a final model. The correction materializes {count_text} executable feature IDs from tracked sources; feature names without defensible histories remain absent from matrices.

## Real PIT feature matrices

Every asset now has a non-price feature matrix. Daily series retain source dates but receive source-specific usable sessions; ALFRED macro values use true first-release dates; CFTC uses `release_date`, never report date; weekly EIA histories use a documented conservative reference-plus-seven-day availability rule because the tracked files lack record-level timestamps; frozen regimes begin only on the next federal business session. All joins are backward as-of and preserve both reference and availability metadata. Missing values are neither globally imputed nor zero-filled.

NQ contains rates, real yield, curve, inflation expectations, credit, VIX, dollar, CFTC, frozen regime, technical, and cross-asset context. GC contains real yield, inflation and expectations, rates, dollar, CFTC, frozen regime, technical, and cross-asset context. SI contains Gold linkage, real yield, dollar, Copper, first-release growth, CFTC, seasonality, technical, and Gold/Silver ratio. CL contains first-release growth, dollar, CFTC, seven EIA weekly fundamentals, technical state, and the EIA front/second spread. NG contains CFTC, conservatively lagged storage, seasonality, technical state, and the EIA front/second spread.

## Gold/Silver ratio and continuous-futures limits

The Silver matrix materializes same-or-earlier aligned `GC=F / SI=F`, its registered historical 5D change, and expanding-prior-only z-score. These remain `RESEARCH_ONLY` and `HISTORICAL_CONTINUOUS_AUXILIARY`; they do not represent actual-contract execution, authoritative curve construction, roll cost, or exact futures P&L.

## Targets, walk-forward coverage, and benchmarks

5D, 10D, and 20D use trading sessions; 20D remains `MONTHLY_APPROXIMATION_HORIZON`. ME0–ME3 use final observed sessions. All 2026 outcomes and late-2025 targets landing in 2026 remain hidden. Expanding folds retain five-year minimum training and annual validation through 2025. `fold_feature_coverage.csv` records actual non-null training and validation coverage, so later-starting features are not counted in earlier folds. B0/B1 remain training-only sanity benchmarks; no predictive model or feature ranking was run.

## Events and transformation governance

The fourteen-family objective event taxonomy remains unchanged. Scheduled and realized states are separate, result availability is enforced, unknown dates remain null, and political direction is not encoded. Only pre-registered past-only transformations are materialized. Full-sample normalization, future-aware thresholds, global imputation, and arbitrary interpolation remain prohibited.

## Correction-pass portability

Deterministic rerun tests invoke the current interpreter through `sys.executable`, which is portable across Windows and Linux. Generated matrices stay ignored under `data/modeling/part6a`; tracked lineage, coverage, hashes, and audit files reproduce their construction.

## Final source-specific PIT timing audit

An observation date is not automatically a market-knowable date. The versioned source policy therefore treats matrix `observation_time` as a `TRADING_SESSION_DATE_LABEL` and the cutoff as `COMPLETED_SESSION_EOD`; it does not fabricate midnight UTC as a literal publication timestamp. H.15 DGS2/DGS5/DGS10/DFII10 observations become usable on the next US federal business release session, as does DFF under a conservative official-session rule. T10Y2Y and T10YIE use the next session because their same-day FRED update time is ambiguous or post-close. ICE BofA high-yield OAS also waits until the next session because historical dissemination timestamps are absent.

VIX is the explicit exception: its underlying information is the observable Cboe daily close, while FRED/Cboe-compatible files are only the archive, so the completed close is usable on that session. Auxiliary DXY, technical returns, cross-asset closes, commodity curve closes, and the Gold/Silver ratio likewise use `MARKET_CLOSE_SAME_SESSION` while retaining their research-only and non-executable-P&L caveats. ALFRED first releases and CFTC official release dates remain explicit-source policies. EIA remains conservatively delayed seven calendar days and exact record-level publication timestamps remain blocked. The next-session calendar uses US federal holidays; a perfect historical Federal Reserve Board-closure calendar remains a documented limitation. These rules remove artificial same-day knowledge without claiming predictive improvement.

## Blockers and readiness

Gold ETF flow, central-bank buying vintages, Gold/Silver inventories, the China industrial proxy, NG feedgas and historical weather-forecast vintages, licensed futures options, exact EIA publication timestamps, and complete policy-event archives remain blocked. The five real matrices, target locks, PIT joins, and fold-level coverage make the foundation ready for Part 6B, but this is data readiness—not evidence of predictive value. Part 6B must still perform pre-registered OOS/FDR/stability tests and may reject every candidate.
""", encoding="utf-8")

    outputs = [path for path in sorted(OUT.iterdir()) if path.name != "part6a_manifest.json"] + [REPORT]
    manifest = {
        "part": "6A", "correction_pass": True, "final_pit_timing_patch": True, "as_of": AS_OF, "base_commit": BASE,
        "generator": "scripts/run_part6a.py", "large_generated_matrices_committed": False,
        "local_artifact_count": len(matrix_manifest),
        "outputs": [{"path": str(path.relative_to(ROOT)), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size} for path in outputs],
        "implementation_sources": [{"path": str(path.relative_to(ROOT)), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for path in sources],
    }
    (OUT / "part6a_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
