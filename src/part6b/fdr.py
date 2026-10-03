"""Deterministic Benjamini-Hochberg correction."""
from __future__ import annotations

import numpy as np
import pandas as pd


def benjamini_hochberg(values) -> np.ndarray:
    p = np.asarray(values, dtype=float); result = np.full(len(p), np.nan)
    valid = np.flatnonzero(np.isfinite(p))
    if not len(valid):
        return result
    order = valid[np.argsort(p[valid], kind="mergesort")]; ranked = p[order]
    adjusted = ranked * len(ranked) / np.arange(1, len(ranked) + 1)
    adjusted = np.minimum.accumulate(adjusted[::-1])[::-1]
    result[order] = np.minimum(adjusted, 1.0)
    return result


def apply_part6b_fdr(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy(); result["asset_target_q"] = np.nan; result["global_primary_q"] = np.nan; result["secondary_q"] = np.nan
    for _, idx in result.groupby(["asset", "target", "task"], sort=True).groups.items():
        result.loc[idx, "asset_target_q"] = benjamini_hochberg(result.loc[idx, "raw_p"])
    primary = result["target"].isin(["5D", "10D", "ME0", "ME1", "ME2", "ME3"])
    for task in ["continuous", "direction"]:
        idx = result.index[primary & result["task"].eq(task)]
        result.loc[idx, "global_primary_q"] = benjamini_hochberg(result.loc[idx, "raw_p"])
    idx = result.index[result["target"].eq("20D")]
    result.loc[idx, "secondary_q"] = benjamini_hochberg(result.loc[idx, "raw_p"])
    return result
