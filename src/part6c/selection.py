"""Deterministic selection from frozen Part 6B evidence only."""
from __future__ import annotations

import pandas as pd

MODEL_ORDER = {"OLS": 0, "RIDGE": 1, "ELASTIC_NET": 2, "LOGISTIC_L2": 3}
VARIANT_ORDER = {"CORE_ONLY": 0, "ALL_EXECUTABLE": 1}


def select_components(shortlist: pd.DataFrame, aggregate: pd.DataFrame, package_ids: dict[str, str], assets: list[str], targets: list[str]) -> pd.DataFrame:
    rows = []
    for asset in assets:
        for target in targets:
            for task in ["continuous", "direction"]:
                candidates = shortlist[(shortlist.asset.eq(asset)) & shortlist.target.eq(target) & shortlist.task.eq(task)].copy()
                if len(candidates):
                    if not candidates.benchmark_delta.gt(0).all():
                        raise ValueError(f"non-improving shortlist row: {asset}/{target}/{task}")
                    candidates["_variant_rank"] = candidates.variant.map(VARIANT_ORDER).fillna(99)
                    candidates["_model_rank"] = candidates.model_family.map(MODEL_ORDER).fillna(99)
                    selected = candidates.sort_values(
                        ["aggregate_loss", "_variant_rank", "_model_rank", "model_family", "variant"],
                        kind="mergesort",
                    ).iloc[0]
                    component_type = "SELECTED_PREDICTIVE_MODEL"
                    selection_source = "LOWEST_FROZEN_PART6B_SHORTLIST_LOSS"
                else:
                    fallback_ids = ["B0_ZERO", "B1_EXPANDING_MEAN"] if task == "continuous" else ["B2_BASE_RATE"]
                    fallback = aggregate[
                        aggregate.asset.eq(asset) & aggregate.target.eq(target) & aggregate.task.eq(task)
                        & aggregate.model_family.isin(fallback_ids)
                    ].copy()
                    if fallback.empty:
                        raise ValueError(f"missing benchmark fallback: {asset}/{target}/{task}")
                    fallback["_fallback_rank"] = fallback.model_family.map({name: i for i, name in enumerate(fallback_ids)})
                    selected = fallback.sort_values(["aggregate_loss", "_fallback_rank", "model_family"], kind="mergesort").iloc[0]
                    component_type = "BENCHMARK_FALLBACK"
                    selection_source = "NO_VALIDATED_PART6B_SHORTLIST_FALLBACK"
                rows.append({
                    "asset": asset, "model_package_id": package_ids[asset], "target": target, "task": task,
                    "component_type": component_type, "model_family": selected.model_family,
                    "variant": selected.variant, "selection_source": selection_source,
                    "frozen_part6b_aggregate_loss": float(selected.aggregate_loss),
                    "frozen_part6b_benchmark_delta": float(selected.benchmark_delta),
                    "oos_sample_size": int(selected.n_oos), "eligible_fold_count": int(selected.eligible_fold_count),
                    "predictive": component_type == "SELECTED_PREDICTIVE_MODEL",
                })
    return pd.DataFrame(rows)

