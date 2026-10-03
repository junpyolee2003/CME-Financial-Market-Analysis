"""Stable Part 6C dashboard contract constants and JSON normalization."""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd


ASSET_DISPLAY_NAMES_KO = {
    "NQ": "나스닥 100 선물",
    "GC": "금 선물",
    "SI": "은 선물",
    "CL": "WTI 원유 선물",
    "NG": "천연가스 선물",
}

LIMITATIONS = [
    "Research forecast from historical continuous auxiliary series; not exact futures P&L.",
    "2026 feature rows are inference-only and contain no target outcomes.",
    "Exact CME futures reference price requires a governed runtime provider.",
    "Post-selection calibration diagnostics are not a fully untouched test set.",
]


def json_safe(value: Any) -> Any:
    """Convert pandas/numpy values to deterministic strict-JSON primitives."""
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return None if not math.isfinite(float(value)) else float(value)
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat()
    if value is pd.NA or value is None:
        return None
    return value
