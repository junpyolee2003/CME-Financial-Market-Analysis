"""Evidence-only Part 6B feature/family governance."""
from __future__ import annotations

import numpy as np
import pandas as pd

PRIMARY = {"5D", "10D", "ME0", "ME1", "ME2", "ME3"}
DEFERRED = {"DEFERRED_PROVIDER", "DEFERRED_LICENSE"}


def feature_decisions(metadata, tests: pd.DataFrame, stability: pd.DataFrame, coefficients: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for fid, item in sorted(metadata.items(), key=lambda pair: (pair[1].asset, pair[0])):
        evidence = tests[(tests["unit_type"].eq("feature")) & tests["unit_id"].eq(fid)] if len(tests) else pd.DataFrame()
        primary = evidence[evidence["target"].isin(PRIMARY)] if len(evidence) else evidence
        secondary = evidence[evidence["target"].eq("20D")] if len(evidence) else evidence
        stable = stability[(stability["unit_type"].eq("feature")) & stability["unit_id"].eq(fid)] if len(stability) else pd.DataFrame()
        primary_q = float(primary["global_primary_q"].min()) if len(primary) and primary["global_primary_q"].notna().any() else np.nan
        secondary_q = float(secondary["secondary_q"].min()) if len(secondary) and secondary["secondary_q"].notna().any() else np.nan
        fold_share = float(stable["positive_fold_share"].max()) if len(stable) else np.nan
        best_improvement = float(primary["absolute_loss_improvement"].max()) if len(primary) else np.nan
        coef = coefficients[coefficients["feature_id"].eq(fid)] if len(coefficients) else pd.DataFrame()
        sign_stability = float(coef["dominant_sign_share"].max()) if len(coef) else np.nan
        if item.eligibility in DEFERRED:
            decision, reason = item.eligibility, "SOURCE_OR_LICENSE_NOT_EXECUTABLE"
        elif item.pit_status == "PIT_UNSAFE":
            decision, reason = "REJECTED_PIT_RISK", "FROZEN_PART6A_PIT_STATUS_UNSAFE"
        elif not item.executable:
            decision, reason = "REJECTED_DATA_QUALITY", "NO_EXECUTABLE_PART6A_MATRIX_HISTORY"
        elif item.source_role == "RESEARCH_ONLY" or item.eligibility in {"RESEARCH_ONLY", "LOW_FREQUENCY_CONTEXT", "SECONDARY_CONTEXT"}:
            decision, reason = "SECONDARY_CONTEXT", "RESEARCH_ONLY_OR_CONTEXT_SOURCE_ROLE_CANNOT_BE_CORE"
        elif np.isfinite(primary_q) and primary_q <= .05 and best_improvement > 0 and fold_share >= .60:
            decision, reason = "CORE_RETAINED", "PRIMARY_OOS_IMPROVEMENT_GLOBAL_BH_AND_FOLD_RULE_PASSED"
        elif best_improvement > 0 and np.isfinite(fold_share) and fold_share >= .50:
            decision, reason = "CONDITIONAL_RETAINED", "POSITIVE_OOS_EVIDENCE_WITH_WEAKER_FDR_OR_STABILITY"
        elif best_improvement > 0:
            decision, reason = "REJECTED_UNSTABLE", "AGGREGATE_IMPROVEMENT_FAILED_FOLD_STABILITY"
        else:
            decision, reason = "REJECTED_NO_OOS_VALUE", "NO_POSITIVE_DEFENSIBLE_PRIMARY_OOS_INCREMENT"
        rows.append({"asset": item.asset, "feature_id": fid, "feature_family": item.family, "registry_model_eligibility": item.eligibility, "source_role": item.source_role, "executable": item.executable, "tested_targets": ";".join(sorted(evidence.target.unique())) if len(evidence) else "", "primary_q_min": primary_q, "secondary_q_min": secondary_q, "positive_fold_share": fold_share, "coefficient_sign_stability": sign_stability, "subsample_status": "SEE_SUBSAMPLE_STABILITY", "regime_status": "SEE_REGIME_STABILITY", "missingness_status": "SEE_MISSINGNESS_SENSITIVITY" if item.executable else "NOT_APPLICABLE", "roll_status": "LIMITED_NO_EXACT_ROLL_MAP" if item.source_role == "HISTORICAL_CONTINUOUS_AUXILIARY" else "NOT_APPLICABLE", "part6b_decision": decision, "decision_reason": reason, "limitations": "20D alone cannot promote; research-only cannot be core"})
    return pd.DataFrame(rows)


def family_decisions(feature_table: pd.DataFrame, tests: pd.DataFrame, stability: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (asset, family), group in feature_table.groupby(["asset", "feature_family"], sort=True):
        evidence = tests[(tests["unit_type"].eq("family")) & tests["asset"].eq(asset) & tests["unit_id"].eq(family)] if len(tests) else pd.DataFrame()
        primary = evidence[evidence["target"].isin(PRIMARY)] if len(evidence) else evidence
        stable = stability[(stability["unit_type"].eq("family")) & stability["asset"].eq(asset) & stability["unit_id"].eq(family)] if len(stability) else pd.DataFrame()
        q = float(primary["global_primary_q"].min()) if len(primary) and primary["global_primary_q"].notna().any() else np.nan
        improvement = float(primary["absolute_loss_improvement"].max()) if len(primary) else np.nan
        share = float(stable["positive_fold_share"].max()) if len(stable) else np.nan
        if np.isfinite(q) and q <= .05 and improvement > 0 and share >= .60: status = "SUPPORTED_PRIMARY_OOS"
        elif improvement > 0 and share >= .50: status = "CONDITIONAL_OOS"
        elif improvement > 0: status = "UNSTABLE"
        else: status = "NO_OOS_VALUE"
        rows.append({"asset": asset, "feature_family": family, "feature_count": len(group), "primary_targets_tested": ";".join(sorted(primary.target.unique())) if len(primary) else "", "best_primary_loss_improvement": improvement, "global_primary_q_min": q, "positive_fold_share": share, "stability_status": "STABLE" if share >= .60 else "WEAK_OR_UNSTABLE", "part6b_family_status": status, "limitations": "Associational OOS evidence; no causal claim"})
    return pd.DataFrame(rows)
