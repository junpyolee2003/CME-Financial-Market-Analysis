"""Stable dashboard labels and strict-JSON normalization."""
from __future__ import annotations

import math
from typing import Any
import numpy as np
import pandas as pd

ASSET_DISPLAY_NAMES_KO = {"NQ":"나스닥 100", "GC":"금", "SI":"은", "CL":"WTI 원유", "NG":"천연가스"}
STRATEGY_LABELS_KO = {
    "overall_status":"종합 전략 상태", "tactical_direction":"단기 방향", "swing_confirmation":"중기 확인",
    "forecast_evidence":"예측 근거", "probability":"확률", "expected_return":"예상수익률",
    "data_as_of":"데이터 기준시점", "execution_blockers":"실행 제한 사유",
}


def json_safe(value: Any) -> Any:
    if isinstance(value, dict): return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)): return [json_safe(v) for v in value]
    if isinstance(value, np.integer): return int(value)
    if isinstance(value, (float, np.floating)): return None if not math.isfinite(float(value)) else float(value)
    if isinstance(value, (pd.Timestamp,)): return value.isoformat()
    if value is pd.NA or value is None: return None
    return value
