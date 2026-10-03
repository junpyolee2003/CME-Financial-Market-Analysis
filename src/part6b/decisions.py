"""Row-coherent evidence governance for Part 6B features and families."""
from __future__ import annotations

import numpy as np
import pandas as pd

PRIMARY = {"5D", "10D", "ME0", "ME1", "ME2", "ME3"}
DEFERRED = {"DEFERRED_PROVIDER", "DEFERRED_LICENSE"}
CELL_KEYS = ["asset", "target", "task", "unit_type", "unit_id"]
MINIMUM_EVIDENCE_OBSERVATIONS = 30


def _coherent_cells(evidence: pd.DataFrame, stability: pd.DataFrame) -> pd.DataFrame:
    if evidence.empty or stability.empty:
        return pd.DataFrame()
    columns = CELL_KEYS + ["eligible_fold_count", "positive_fold_share", "instability_flag"]
    cells = evidence.merge(stability[columns], on=CELL_KEYS, how="inner", validate="one_to_one")
    cells["adequate_coverage"] = cells["n_oos"].ge(MINIMUM_EVIDENCE_OBSERVATIONS) & cells["eligible_fold_count"].gt(0)
    cells["no_instability_disqualifier"] = ~cells["instability_flag"].astype(bool)
    cells["coherent_conditional"] = (
        cells["target"].isin(PRIMARY)
        & cells["absolute_loss_improvement"].gt(0)
        & cells["positive_fold_share"].ge(.50)
        & cells["adequate_coverage"]
        & cells["no_instability_disqualifier"]
    )
    cells["coherent_core"] = cells["coherent_conditional"] & cells["global_primary_q"].le(.05) & cells["positive_fold_share"].ge(.60)
    return cells


def _support_cell(cells: pd.DataFrame, column: str) -> pd.Series | None:
    qualifying = cells[cells[column]].copy() if len(cells) else cells
    if qualifying.empty:
        return None
    qualifying["_q"] = qualifying["global_primary_q"].fillna(np.inf)
    return qualifying.sort_values(
        ["_q", "absolute_loss_improvement", "positive_fold_share", "target", "task"],
        ascending=[True, False, False, True, True], kind="mergesort",
    ).iloc[0]


def _support_fields(support: pd.Series | None) -> dict:
    if support is None:
        return {"support_target": None, "support_task": None, "support_global_primary_q": np.nan, "support_loss_improvement": np.nan, "support_positive_fold_share": np.nan}
    return {
        "support_target": support["target"], "support_task": support["task"],
        "support_global_primary_q": float(support["global_primary_q"]),
        "support_loss_improvement": float(support["absolute_loss_improvement"]),
        "support_positive_fold_share": float(support["positive_fold_share"]),
    }


def feature_decisions(metadata, tests: pd.DataFrame, stability: pd.DataFrame, coefficients: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for fid, item in sorted(metadata.items(), key=lambda pair: (pair[1].asset, pair[0])):
        evidence = tests[(tests["unit_type"].eq("feature")) & tests["asset"].eq(item.asset) & tests["unit_id"].eq(fid)] if len(tests) else pd.DataFrame()
        primary = evidence[evidence["target"].isin(PRIMARY)] if len(evidence) else evidence
        secondary = evidence[evidence["target"].eq("20D")] if len(evidence) else evidence
        stable = stability[(stability["unit_type"].eq("feature")) & stability["asset"].eq(item.asset) & stability["unit_id"].eq(fid)] if len(stability) else pd.DataFrame()
        cells = _coherent_cells(evidence, stable)
        core_support = _support_cell(cells, "coherent_core")
        conditional_support = _support_cell(cells, "coherent_conditional")
        primary_q = float(primary["global_primary_q"].min()) if len(primary) and primary["global_primary_q"].notna().any() else np.nan
        secondary_q = float(secondary["secondary_q"].min()) if len(secondary) and secondary["secondary_q"].notna().any() else np.nan
        fold_share = float(cells["positive_fold_share"].max()) if len(cells) else np.nan
        best_improvement = float(primary["absolute_loss_improvement"].max()) if len(primary) else np.nan
        coef = coefficients[coefficients["feature_id"].eq(fid)] if len(coefficients) else pd.DataFrame()
        sign_stability = float(coef["dominant_sign_share"].max()) if len(coef) else np.nan
        support = None
        if item.eligibility in DEFERRED:
            decision, reason = item.eligibility, "SOURCE_OR_LICENSE_NOT_EXECUTABLE"
        elif item.pit_status == "PIT_UNSAFE":
            decision, reason = "REJECTED_PIT_RISK", "FROZEN_PART6A_PIT_STATUS_UNSAFE"
        elif not item.executable:
            decision, reason = "REJECTED_DATA_QUALITY", "NO_EXECUTABLE_PART6A_MATRIX_HISTORY"
        elif item.source_role == "RESEARCH_ONLY" or item.eligibility in {"RESEARCH_ONLY", "LOW_FREQUENCY_CONTEXT", "SECONDARY_CONTEXT"}:
            decision, reason = "SECONDARY_CONTEXT", "RESEARCH_ONLY_OR_CONTEXT_SOURCE_ROLE_CANNOT_BE_CORE"
        elif core_support is not None:
            decision, reason, support = "CORE_RETAINED", "SAME_PRIMARY_CELL_PASSED_OOS_BH_COVERAGE_AND_FOLD_RULES", core_support
        elif conditional_support is not None:
            decision, reason, support = "CONDITIONAL_RETAINED", "SAME_PRIMARY_CELL_HAS_POSITIVE_OOS_VALUE_WITH_WEAKER_FDR_OR_STABILITY", conditional_support
        elif best_improvement > 0:
            decision, reason = "REJECTED_UNSTABLE", "NO_SINGLE_PRIMARY_CELL_PASSED_COHERENT_FOLD_STABILITY"
        else:
            decision, reason = "REJECTED_NO_OOS_VALUE", "NO_POSITIVE_DEFENSIBLE_PRIMARY_OOS_INCREMENT"
        rows.append({
            "asset": item.asset, "feature_id": fid, "feature_family": item.family,
            "registry_model_eligibility": item.eligibility, "source_role": item.source_role,
            "executable": item.executable, "tested_targets": ";".join(sorted(evidence.target.unique())) if len(evidence) else "",
            "primary_q_min": primary_q, "secondary_q_min": secondary_q, "positive_fold_share": fold_share,
            "coefficient_sign_stability": sign_stability, "subsample_status": "SEE_SUBSAMPLE_STABILITY",
            "regime_status": "SEE_REGIME_STABILITY", "missingness_status": "SEE_MISSINGNESS_SENSITIVITY" if item.executable else "NOT_APPLICABLE",
            "roll_status": "LIMITED_NO_EXACT_ROLL_MAP" if item.source_role == "HISTORICAL_CONTINUOUS_AUXILIARY" else "NOT_APPLICABLE",
            **_support_fields(support), "part6b_decision": decision, "decision_reason": reason,
            "limitations": "20D alone cannot promote; research-only cannot be core; support must be one target/task cell",
        })
    return pd.DataFrame(rows)


def family_decisions(feature_table: pd.DataFrame, tests: pd.DataFrame, stability: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (asset, family), group in feature_table.groupby(["asset", "feature_family"], sort=True):
        evidence = tests[(tests["unit_type"].eq("family")) & tests["asset"].eq(asset) & tests["unit_id"].eq(family)] if len(tests) else pd.DataFrame()
        primary = evidence[evidence["target"].isin(PRIMARY)] if len(evidence) else evidence
        stable = stability[(stability["unit_type"].eq("family")) & stability["asset"].eq(asset) & stability["unit_id"].eq(family)] if len(stability) else pd.DataFrame()
        cells = _coherent_cells(evidence, stable)
        core_support = _support_cell(cells, "coherent_core")
        conditional_support = _support_cell(cells, "coherent_conditional")
        q = float(primary["global_primary_q"].min()) if len(primary) and primary["global_primary_q"].notna().any() else np.nan
        improvement = float(primary["absolute_loss_improvement"].max()) if len(primary) else np.nan
        share = float(cells["positive_fold_share"].max()) if len(cells) else np.nan
        support = core_support if core_support is not None else conditional_support
        if core_support is not None: status = "SUPPORTED_PRIMARY_OOS"
        elif conditional_support is not None: status = "CONDITIONAL_OOS"
        elif improvement > 0: status = "UNSTABLE"
        else: status = "NO_OOS_VALUE"
        rows.append({
            "asset": asset, "feature_family": family, "feature_count": len(group),
            "primary_targets_tested": ";".join(sorted(primary.target.unique())) if len(primary) else "",
            "best_primary_loss_improvement": improvement, "global_primary_q_min": q, "positive_fold_share": share,
            "stability_status": "STABLE" if support is not None else "WEAK_OR_UNSTABLE",
            **_support_fields(support), "part6b_family_status": status,
            "limitations": "Associational OOS evidence; support must be one target/task cell; no causal claim",
        })
    return pd.DataFrame(rows)
