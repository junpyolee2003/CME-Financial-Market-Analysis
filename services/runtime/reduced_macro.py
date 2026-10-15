"""Missingness-aware *descriptive* macro context; not a re-fitted or traded model.

A deliberately separate operational candidate when 31-input frozen-v2 inference is
blocked.  Observations are current FRED values, not point-in-time ALFRED releases.
Never emit calibrated probabilities, orders or performance claims.  Historical
predictive/backtest eligibility requires a separately versioned OOS study.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from calendar import monthrange
from math import isfinite
from typing import Any

from services.runtime.store import RuntimeStateStore
from services.runtime.clocks import available, clocks

MODEL_ID = "reduced_macro_descriptive_v1"
DATASET_ID = "REDUCED_MACRO_CONTEXT"

# (source id, max calendar age, lag, vote sense). A +1 growth signal means
# stronger current activity; +1 inflation is rising inflation pressure;
# +1 tightness means tighter financing. These are not NQ return predictions.
FAMILIES: dict[str, tuple[tuple[str, int, int, int, str], ...]] = {
    "growth": (
        ("GDPC1", 140, 1, +1, "QUARTERLY_LEVEL_CHANGE"),
        ("UNRATE", 65, 1, -1, "MONTHLY_LEVEL_CHANGE"),
        ("ICSA", 21, 4, -1, "FOUR_WEEK_LEVEL_CHANGE"),
    ),
    "inflation": (
        ("CPILFENS", 75, 1, +1, "YOY_INFLATION_RATE_CHANGE"),
        ("PCEPILFE", 75, 1, +1, "YOY_INFLATION_RATE_CHANGE"),
        ("T10YIE", 12, 5, +1, "FIVE_OBSERVATION_LEVEL_CHANGE"),
    ),
    "financial_tightness": (
        ("DGS10", 12, 5, +1, "FIVE_OBSERVATION_LEVEL_CHANGE"),
        ("DFII10", 12, 5, +1, "FIVE_OBSERVATION_LEVEL_CHANGE"),
        ("BAMLH0A0HYM2", 12, 5, +1, "FIVE_OBSERVATION_LEVEL_CHANGE"),
    ),
}
MIN_FAMILY_COUNTS = {"growth": 2, "inflation": 2, "financial_tightness": 1}


def _utc(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return result if result.tzinfo is not None else None


def _vote(store: RuntimeStateStore, key: str, *, max_age_days: int,
          lag: int, sense: int, method: str, now: datetime) -> dict:
    """Validate collection + observation clocks before deriving an ordinal vote."""
    record = store.read("fred", key) or {}
    missing = {"dataset_id": key, "usable": False, "state": "UNAVAILABLE",
               "method": method, "vote": None, "observed_at": None, "clocks": clocks(record)}
    if record.get("source_role") != "CURRENT_OPERATIONAL_OFFICIAL":
        return missing
    retrieved = _utc(record.get("last_successful_update"))
    if retrieved is None or not 0 <= (now - retrieved).total_seconds() <= 48 * 3600:
        return {**missing, "state": "COLLECTION_STALE"}
    observations = record.get("observations")
    if not isinstance(observations, list):
        return missing
    values: list[tuple[date, float]] = []
    for row in observations:
        try:
            day = date.fromisoformat(str(row["observation_date"])[:10])
            value = float(row["value"])
            if isinstance(row.get("value"), bool) or not isfinite(value) or day > now.date() or not available(row, now):
                continue
            values.append((day, value))
        except (KeyError, ValueError, TypeError):
            continue
    # Conflicting duplicates are not an arbitrary last-writer vote.
    unique = {}
    for day, value in values:
        if day in unique and unique[day] != value:
            return {**missing, "state": "CONFLICTING_OBSERVATIONS"}
        unique[day] = value
    values = sorted(unique.items())
    if not values:
        return missing
    observed_at = values[-1][0]
    # FRED quarterly GDP is stamped at quarter START, not release day.
    # Measure completed-period age separately instead of rejecting a normal
    # Q2 observation in October merely because its label is April 1.
    period_end = observed_at
    if method == "QUARTERLY_LEVEL_CHANGE":
        month = ((observed_at.month-1)//3+1)*3
        period_end = date(observed_at.year,month,monthrange(observed_at.year,month)[1])
        if period_end > now.date():
            return {**missing,"state":"INCOMPLETE_OBSERVATION_PERIOD","observed_at":observed_at.isoformat()}
    elif method in {"MONTHLY_LEVEL_CHANGE", "YOY_INFLATION_RATE_CHANGE"}:
        period_end = date(observed_at.year,observed_at.month,monthrange(observed_at.year,observed_at.month)[1])
        if period_end > now.date():
            return {**missing,"state":"INCOMPLETE_OBSERVATION_PERIOD","observed_at":observed_at.isoformat()}
    age = (now.date() - period_end).days
    missing["observed_period_end"] = period_end.isoformat()
    missing["observation_age_days"] = age
    if age > max_age_days:
        return {**missing, "state": "OBSERVATION_STALE",
                "observed_at": observed_at.isoformat()}
    # Strict consecutive calendar months for YoY change; never use row offsets
    # across a missing month (e.g., avoid comparing October 2026 with June 2025).
    if method == "YOY_INFLATION_RATE_CHANGE":
        months = {(day.year * 12 + day.month): (day, value) for day, value in values}
        m = observed_at.year * 12 + observed_at.month
        required = [m, m - 1, m - 12, m - 13]
        if not all(item in months for item in required):
            return {**missing, "state": "INSUFFICIENT_YOY_HISTORY",
                    "observed_at": observed_at.isoformat()}
        v, v_prev = months[m][1], months[m - 1][1]
        v_yoy, v_prev_yoy = months[m - 12][1], months[m - 13][1]
        if v_yoy <= 0 or v_prev_yoy <= 0:
            return {**missing, "state": "INVALID_YOY_BASE",
                    "observed_at": observed_at.isoformat()}
        change = (v / v_yoy - 1) - (v_prev / v_prev_yoy - 1)
    else:
        if len(values) <= lag:
            return {**missing, "state": "INSUFFICIENT_HISTORY",
                    "observed_at": observed_at.isoformat()}
        change = values[-1][1] - values[-1 - lag][1]
    # Zero is a neutral vote, not evidence for an expansion/slowdown sign.
    sign = 1 if change * sense > 0 else -1 if change * sense < 0 else 0
    return {**missing, "usable": True, "state": "USABLE_CURRENT_OBSERVATION",
            "vote": sign, "observed_at": observed_at.isoformat()}


def reduced_macro_context(*, store: RuntimeStateStore | None = None,
                          now: datetime | None = None) -> dict:
    """Compute available-feature context with explicit per-family minimums.

    A descriptive scenario may be reported after one provider fails; insufficient
    pillar coverage results in NO_CLASSIFICATION, never a neutral market call.
    """
    store = store or RuntimeStateStore()
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    now = now.astimezone(timezone.utc)
    families, details = {}, []
    for family, specs in FAMILIES.items():
        records = [
            _vote(store, series_id, max_age_days=age, lag=lag, sense=sense,
                  method=method, now=now)
            for series_id, age, lag, sense, method in specs
        ]
        details += records
        votes = [x["vote"] for x in records if x["usable"]]
        min_count = MIN_FAMILY_COUNTS[family]
        families[family] = {
            "usable_count": len(votes), "possible_count": len(specs),
            "required_count": min_count,
            "coverage_met": len(votes) >= min_count,
            "direction_score": sum(votes) / len(votes) if votes else None,
            "available_dataset_ids": [x["dataset_id"] for x in records if x["usable"]],
            "missing_dataset_ids": [x["dataset_id"] for x in records if not x["usable"]],
        }
    enough = all(row["coverage_met"] for row in families.values())
    growth = families["growth"]["direction_score"]
    inflation = families["inflation"]["direction_score"]
    tightness = families["financial_tightness"]["direction_score"]
    no_decision = "INSUFFICIENT_CURRENT_INPUTS"
    if not enough or growth is None or inflation is None or growth == 0 or inflation == 0:
        regime = no_decision
    elif growth > 0 and inflation > 0:
        # Financial tightness is descriptive, not an estimated transition probability.
        regime = "Overheating_Late_Expansion" if tightness is not None and tightness > 0 else "Reflation_Recovery"
    elif growth < 0 and inflation > 0:
        regime = "High_Inflation_Slowdown"
    elif growth < 0 and inflation < 0:
        regime = "Disinflationary_Slowdown"
    else:
        regime = "Disinflationary_Expansion"

    usable = sum(row["usable_count"] for row in families.values())
    # Do not equate unavailable risk inputs with 'risk-neutral'.
    risk = "UNKNOWN"
    risk_votes = [x["vote"] for x in details if x["dataset_id"] in
                  {"BAMLH0A0HYM2", "DFII10"} and x["usable"]]
    if len(risk_votes) == 2:
        risk_total = sum(risk_votes)
        risk = "Risk_Off" if risk_total > 0 else "Risk_On" if risk_total < 0 else "Mixed_Neutral"
    status = ("REDUCED_DESCRIPTIVE_AVAILABLE"
              if enough and regime != no_decision else "INSUFFICIENT_CURRENT_INPUTS")
    return {
        "schema_version": "1.0", "dataset_id": DATASET_ID,
        "model_id": MODEL_ID, "model_revision": "1.1.0", "status": status, "source_mode": "REDUCED_FEATURE_MACRO_CONTEXT_V1",
        "operational_mode": "REDUCED_DESCRIPTIVE_CONTEXT" if status == "REDUCED_DESCRIPTIVE_AVAILABLE" else "NO_CLASSIFICATION_INSUFFICIENT_COVERAGE",
        "source_role": "CURRENT_FRED_OBSERVATION_DERIVED_NOT_HISTORICAL_PIT",
        "final_regime": regime, "economic_regime": regime,
        "statistical_regime": "NOT_RERUN_FROZEN_ENGINE",
        "risk_overlay": risk, "confidence": None,
        "data_coverage_ratio": round(usable / sum(map(len, FAMILIES.values())), 4),
        "family_coverage": families, "input_audit": details,
        "evidence_state": "DESCRIPTIVE_ONLY_UNVALIDATED_REDUCED_FEATURES",
        "evaluation_status": "NOT_BACKTESTED_OR_PIT_VALIDATED",
        "forecast_probability": None, "trade_signal": None,
        "execution_permitted": False,
        "refit_performed": False, "frozen_model_mutated": False,
        "effective_date": now.isoformat(), "recorded_at": now.isoformat(),
        "computed_at": now.isoformat(), "freshness_status":
            "CURRENT_SCHEDULED" if status == "REDUCED_DESCRIPTIVE_AVAILABLE" else "UNAVAILABLE",
        # The Next.js regimeSchema requires a safe display label for every regime.
        "freshness_label_ko": ("현재 FRED 관측 기반 · 설명 분석" if status == "REDUCED_DESCRIPTIVE_AVAILABLE"
                               else "입력자료 부족 · 분석 보류"),
        "realtime_claim": False, "pit_status": "CURRENT_FINAL_VINTAGE_NOT_HISTORICAL_PIT",
        "limitations": [
            "현재 FRED 관측을 활용한 축소형 규칙 기반 설명 모델입니다. 31개 입력의 검증된 동결 모델이 아닙니다.",
            "데이터 수집 성공/관측일 확인과 최초 공표·실제 이용가능 시각을 구분합니다.",
            "CPI·PCE는 전년동월비 인플레이션율의 월간 변화로 평가합니다.",
            "확률, 성과, NQ/MNQ 미래 방향, 매매 신호 또는 승인된 전략을 산출하지 않습니다.",
        ],
    }
