"""Deterministic operational analysis over automatically refreshed runtime data.

This layer never refits or mutates frozen Parts 6B/6C/7 research artifacts.  It is
descriptive decision support only and is recomputed from the latest runtime store.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from math import isfinite

import pandas as pd

from services.runtime.market import MARKET_SYMBOLS, market_record
from services.runtime.store import RuntimeStateStore
from services.runtime.universe import current_universe_records
from services.runtime.universe import current_universe_payload


# Maximum observational age for a descriptive *current* fallback, not a
# publication-time forecast or a guarantee that all revisions are point-in-time.
_MACRO_OBSERVATION_MAX_AGE_DAYS = {
    "GDPC1": 140, "UNRATE": 65, "ICSA": 21,
    "CPILFENS": 75, "PCEPILFE": 75,
    "T10YIE": 12, "DGS10": 12, "DFII10": 12,
    "BAMLH0A0HYM2": 12,
}


def _observations(dataset_id: str) -> list[dict]:
    record = RuntimeStateStore().read("fred", dataset_id) or {}
    rows = record.get("observations") or []
    if not rows:
        return []
    try:
        now = datetime.now(timezone.utc)
        collected = datetime.fromisoformat(record["last_successful_update"].replace("Z", "+00:00"))
        observed = datetime.fromisoformat(str(rows[-1]["observation_date"])[:10] + "T00:00:00+00:00")
        if collected.tzinfo is None:
            return []
        poll_age = (now - collected).total_seconds()
        observation_age = (now.date() - observed.date()).days
        max_age = _MACRO_OBSERVATION_MAX_AGE_DAYS.get(dataset_id, 12)
        if not (0 <= poll_age <= 48 * 3600 and 0 <= observation_age <= max_age):
            return []
    except (AttributeError, KeyError, TypeError, ValueError):
        return []
    return rows


def _direction(dataset_id: str, *, inverse: bool = False, lookback: int = 1) -> int | None:
    rows = _observations(dataset_id)
    if len(rows) <= lookback:
        return None
    latest = rows[-1].get("value")
    prior = rows[-1 - lookback].get("value")
    if latest is None or prior is None or latest == prior:
        return 0 if latest is not None and prior is not None else None
    value = 1 if float(latest) > float(prior) else -1
    return -value if inverse else value


def _mean_vote(values: list[int | None]) -> tuple[float | None, int]:
    valid = [float(value) for value in values if value is not None]
    return (sum(valid) / len(valid), len(valid)) if valid else (None, 0)


def _current_daily_auxiliary(record: dict) -> bool:
    """Allow completed-weekend Yahoo context; reject stale replayed observations."""
    try:
        now = datetime.now(timezone.utc)
        collected = datetime.fromisoformat(record["last_successful_update"].replace("Z", "+00:00"))
        observed = datetime.fromisoformat(record["source_timestamp"].replace("Z", "+00:00"))
        if collected.tzinfo is None or observed.tzinfo is None:
            return False
        return (
            0 <= (now - collected).total_seconds() <= 24 * 3600
            and -60 <= (now - observed).total_seconds() <= 5 * 86400
            and record.get("source_role") == "AUXILIARY_CONTINUOUS_MARKET_CONTEXT"
        )
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


def _heuristic_regime_overlay() -> dict:
    growth, growth_n = _mean_vote(
        [
            _direction("GDPC1"),
            _direction("UNRATE", inverse=True),
            _direction("ICSA", inverse=True, lookback=4),
        ]
    )
    inflation, inflation_n = _mean_vote(
        [
            _direction("CPILFENS"),
            _direction("PCEPILFE"),
            _direction("T10YIE"),
        ]
    )
    tightness, tightness_n = _mean_vote(
        [
            _direction("DGS10"),
            _direction("DFII10"),
            _direction("BAMLH0A0HYM2"),
        ]
    )
    if growth is None or inflation is None:
        regime = "INSUFFICIENT_CURRENT_INPUTS"
    elif growth >= 0 and inflation >= 0:
        regime = "Overheating_Late_Expansion" if (tightness or 0) > 0 else "Reflation_Recovery"
    elif growth < 0 and inflation >= 0:
        regime = "High_Inflation_Slowdown"
    elif growth < 0 and inflation < 0:
        regime = "Disinflationary_Slowdown"
    else:
        regime = "Disinflationary_Expansion"

    store = RuntimeStateStore()
    vix = market_record(store, "VIX") or {}
    nq = market_record(store, "NQ") or {}
    risk_votes = []
    if _current_daily_auxiliary(vix) and vix.get("change") is not None:
        risk_votes.append(1 if float(vix["change"]) > 0 else -1)
    if _current_daily_auxiliary(nq) and nq.get("change") is not None:
        risk_votes.append(1 if float(nq["change"]) < 0 else -1)
    hy = _direction("BAMLH0A0HYM2")
    if hy is not None:
        risk_votes.append(hy)
    risk_score = sum(risk_votes) / len(risk_votes) if risk_votes else None
    risk_overlay = (
        "Risk_Off"
        if risk_score is not None and risk_score >= 0.34
        else "Risk_On"
        if risk_score is not None and risk_score <= -0.34
        else "Mixed_Neutral"
    )
    valid_scores = [abs(x) for x in (growth, inflation, tightness) if x is not None]
    return {
        "final_regime": regime,
        "economic_regime": regime,
        "statistical_regime": "NOT_RERUN_FROZEN_ENGINE",
        "risk_overlay": risk_overlay,
        "confidence": sum(valid_scores) / len(valid_scores) if valid_scores else None,
        "evidence_state": "OPERATIONAL_DIRECTION_VOTE",
        "effective_date": datetime.now(timezone.utc).isoformat(),
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "freshness_status": "CURRENT_SCHEDULED" if growth_n + inflation_n + tightness_n >= 5 else "AUXILIARY",
        "freshness_label_ko": "자동 운영 오버레이",
        "source_mode": "OPERATIONAL_HEURISTIC_OVERLAY_NOT_FROZEN_MODEL",
        "refit_performed": False,
        "scores": {
            "growth_direction": growth,
            "inflation_direction": inflation,
            "financial_tightness_direction": tightness,
            "risk_direction": risk_score,
        },
        "input_counts": {
            "growth": growth_n,
            "inflation": inflation_n,
            "financial_tightness": tightness_n,
        },
        "limitations": [
            "동결된 거시 레짐 모델을 재학습·재적합하지 않는 운영용 방향성 오버레이입니다.",
            "점수는 확률이 아니라 최신 관측 변화의 동일가중 방향 투표입니다.",
        ],
    }


def operational_regime_overlay() -> dict:
    """Use validated current model first, then bounded descriptive reduced input.

    Historical last-good regime is retained for reference only; a stale
    validated snapshot cannot silently override sufficiently covered current
    official features.  Never represent reduced context as a trained model.
    """
    from services.runtime.reduced_macro import reduced_macro_context
    reduced = reduced_macro_context()
    try:
        from services.runtime.regime import latest_operational_regime, operational_input_blockers
        operational = latest_operational_regime()
        blockers = operational_input_blockers()
    except Exception:
        operational = None
        blockers = {"status": "UNAVAILABLE",
                    "reason": "OPERATIONAL_INPUT_STATUS_UNAVAILABLE"}

    if operational and operational.get("final_regime"):
        payload = dict(operational)
        payload.setdefault("refit_performed", False)
        payload.setdefault("freshness_label_ko", "동결 보정표본 기반 운영 레짐")
        status = str(payload.get("refresh_status", ""))
        recorded = _parse_utc(payload.get("recorded_at"))
        record_current = recorded is not None and (
            0 <= (datetime.now(timezone.utc) - recorded).total_seconds() <= 48 * 3600
        )
        retained = status.startswith(("RETAINED", "DISCOVERED"))
        effective = _parse_utc(str(payload.get("effective_date", ""))[:10] + "T00:00:00+00:00")
        input_current = effective is not None and 0 <= (datetime.now(timezone.utc) - effective).total_seconds() <= 45 * 86400
        verified = payload.get("baseline_verified") is True and payload.get("calibration_sample_unchanged") is True
        validated_current = (not retained
                             and payload.get("freshness_status") == "CURRENT_SCHEDULED"
                             and record_current and input_current and verified)
        if validated_current:
            payload.setdefault("operational_mode", "VALIDATED_OPERATIONAL_EXTENSION")
            payload.setdefault("current_input_blockers", blockers)
            payload["reduced_feature_context"] = {
                "status": reduced["status"], "data_coverage_ratio": reduced["data_coverage_ratio"],
                "model_id": reduced["model_id"],
            }
            return payload
        if reduced["status"] == "REDUCED_DESCRIPTIVE_AVAILABLE":
            reduced["fallback_reason"] = "VALIDATED_OPERATIONAL_REGIME_STALE"
            reduced["last_validated_reference"] = {
                "effective_date": payload.get("effective_date"),
                "recorded_at": payload.get("recorded_at"),
                "final_regime": payload.get("final_regime"),
                "source_mode": payload.get("source_mode"),
                "status": "HISTORICAL_REFERENCE_ONLY",
            }
            reduced["current_input_blockers"] = blockers
            return reduced
        # Do not claim today's current inference from a retained/old snapshot.
        payload["operational_mode"] = "RETAINED_LAST_VALIDATED"
        payload["freshness_status"] = "STALE"
        payload["refresh_status"] = status or "VALIDATED_SNAPSHOT_TOO_OLD"
        payload["current_input_blockers"] = blockers
        payload["reduced_feature_context"] = reduced
        return payload

    if reduced["status"] == "REDUCED_DESCRIPTIVE_AVAILABLE":
        reduced["fallback_reason"] = "VALIDATED_OPERATIONAL_REGIME_UNAVAILABLE"
        reduced["current_input_blockers"] = blockers
        return reduced

    # Legacy votes are shown only as missing-data detail, never as a reliable
    # current regime when independent family coverage requirements are unmet.
    fallback = _heuristic_regime_overlay()
    fallback["final_regime"] = "INSUFFICIENT_CURRENT_INPUTS"
    fallback["economic_regime"] = "INSUFFICIENT_CURRENT_INPUTS"
    fallback["confidence"] = None
    fallback["risk_overlay"] = "UNKNOWN"
    fallback["freshness_status"] = "UNAVAILABLE"
    fallback["fallback_reason"] = "REDUCED_FEATURE_COVERAGE_INSUFFICIENT"
    fallback["operational_mode"] = "NO_CLASSIFICATION_INSUFFICIENT_COVERAGE"
    fallback["reduced_feature_context"] = reduced
    fallback["current_input_blockers"] = blockers
    return fallback


def _parse_utc(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else None
    except ValueError:
        return None


CROSS = {
    "NQ": ["ES", "DXY", "VIX", "VXN", "HG"],
    "GC": ["SI", "HG", "DXY", "NQ"],
    "SI": ["GC", "HG", "DXY", "NQ"],
    "CL": ["NG", "DXY", "ES", "NQ"],
    "NG": ["CL", "DXY", "HG"],
}


def _returns(record: dict) -> pd.Series:
    bars = list(record.get("bars") or [])
    if record.get("latest_bar_completion_status") == "PROVIDER_DAILY_BAR_MAY_BE_INCOMPLETE" and len(bars) > 1:
        bars = bars[:-1]
    if not bars:
        return pd.Series(dtype=float)
    frame = pd.DataFrame(bars)
    if frame.empty:
        return pd.Series(dtype=float)
    frame["date"] = pd.to_datetime(frame["event_time"], utc=True).dt.date
    frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
    return frame.dropna(subset=["close"]).drop_duplicates("date", keep="last").set_index("date")["close"].pct_change().dropna()


def cross_asset_context(asset: str) -> dict:
    asset = asset.upper()
    store = RuntimeStateStore()
    base_record = market_record(store, asset)
    if not base_record:
        return {"status": "NO_AUTOMATIC_MARKET_CONTEXT", "metrics": [], "source_role": "AUXILIARY_CONTINUOUS_MARKET_CONTEXT"}
    base = _returns(base_record)
    metrics = []
    for other in CROSS.get(asset, []):
        record = market_record(store, other)
        if not record:
            continue
        series = _returns(record)
        joined = pd.concat([base.rename("base"), series.rename("other")], axis=1).dropna().tail(60)
        corr = float(joined["base"].corr(joined["other"])) if len(joined) >= 20 else None
        if corr is not None and not isfinite(corr):
            corr = None
        bars = record.get("bars") or []
        latest = float(bars[-1]["close"]) if bars else None
        metrics.append(
            {
                "series": other,
                "correlation_60d": corr,
                "latest": latest,
                "source_timestamp": record.get("source_timestamp"),
                "source_role": record.get("source_role"),
                "common_sample_end": joined.index.max().isoformat() if len(joined) else None,
                "observation_count": len(joined),
                "correlation_window": 60,
            }
        )
    return {
        "status": "READY_AUTOMATIC_AUXILIARY",
        "asset": asset,
        "metrics": metrics,
        "source_role": "AUXILIARY_CONTINUOUS_MARKET_CONTEXT",
        "realtime_claim": False,
        "computed_at": datetime.now(timezone.utc).isoformat(),
        "causal_claim": False,
        "latest_incomplete_daily_bar_excluded": True,
    }


def nq_fundamental_runtime_summary() -> dict:
    store = RuntimeStateStore()
    records = [
        row
        for row in store.list_provider("sec")
        if str(row.get("dataset_id", "")).startswith("SEC_COMPANY_FACTS_")
    ]
    summary = store.read("sec_summary", "CURRENT_NDX_PROXY") or {}
    universe = current_universe_records(store)
    weights = {
        str(row.get("ticker") or "").upper(): float(row.get("index_weight") or 0.0)
        for row in universe
        if str(row.get("ticker") or "").strip()
    }
    metric_rows = {}
    for company in records:
        ticker = str(company.get("ticker") or "").upper()
        for metric in company.get("metrics") or []:
            yoy = metric.get("yoy_change")
            if yoy is None:
                continue
            metric_rows.setdefault(metric.get("metric"), []).append(
                {"ticker": ticker, "yoy": float(yoy), "weight": weights.get(ticker, 0.0)}
            )

    breadth = {}
    for metric_name in ("revenue", "diluted_eps"):
        rows = metric_rows.get(metric_name) or []
        values = [row["yoy"] for row in rows]
        total_weight = sum(max(0.0, row["weight"]) for row in rows)
        positive_weight = sum(max(0.0, row["weight"]) for row in rows if row["yoy"] > 0)
        breadth[f"{metric_name}_yoy"] = {
            "company_count": len(rows),
            "median_yoy": float(pd.Series(values).median()) if values else None,
            "positive_company_pct": 100.0 * sum(value > 0 for value in values) / len(values) if values else None,
            "positive_proxy_weight_pct": 100.0 * positive_weight / total_weight if total_weight > 0 else None,
            "covered_proxy_weight": total_weight if total_weight > 0 else None,
        }
    return {
        "coverage": summary,
        "universe": {k:v for k,v in current_universe_payload(store).items() if k!="records"},
        "company_record_count": len(records),
        "latest_retrieved_at": max(
            (row.get("retrieved_at") or "" for row in records),
            default=None,
        ),
        "directional_breadth": breadth,
        "source_role": "CURRENT_PROXY_UNIVERSE_NOT_HISTORICAL_MEMBERSHIP",
        "limitations": [
            "동일 fiscal period의 전년 SEC 값이 있고 전년값이 양수인 경우에만 YoY를 계산합니다.",
            "proxy weight breadth는 현재 대시보드 유니버스 맥락이며 역사 Nasdaq-100 지수 집계가 아닙니다.",
        ],
    }


def _strategy_direction(value: object) -> int | None:
    text = str(value or "").upper()
    if any(token in text for token in ("LONG", "BULL")):
        return 1
    if any(token in text for token in ("SHORT", "BEAR")):
        return -1
    if text:
        return 0
    return None


def _current_fast_proxy(record: dict, *, now: datetime | None = None) -> bool:
    """Do not score a cached 1m proxy after collection stops or during replay."""
    if record.get("source_role") != "REALTIME_TRADFI_PROXY_NOT_CME":
        return False
    now = now or datetime.now(timezone.utc)
    try:
        source_at = datetime.fromisoformat(record["source_timestamp"].replace("Z", "+00:00"))
        fetched_at = datetime.fromisoformat(record["last_successful_update"].replace("Z", "+00:00"))
        if source_at.tzinfo is None or fetched_at.tzinfo is None:
            return False
        source_age = (now - source_at).total_seconds()
        fetch_age = (now - fetched_at).total_seconds()
        return -15 <= source_age <= 180 and -15 <= fetch_age <= 180
    except (KeyError, AttributeError, TypeError, ValueError):
        return False


def scenario_context(asset: str, technical: dict | None = None, frozen_strategy: dict | None = None) -> dict:
    asset = asset.upper()
    regime = operational_regime_overlay()
    technical = technical or {}
    indicators = technical.get("indicators") or {}
    store = RuntimeStateStore()
    raw_fast = store.read("fast_market", f"{asset}_FAST_MARKET_OVERLAY") or {}
    fast = raw_fast if _current_fast_proxy(raw_fast) else {}
    factors = []

    trend = indicators.get("trend_state")
    if trend == "TREND_UP":
        factors.append({"factor": "technical_trend", "state": "SUPPORTIVE"})
    elif trend == "TREND_DOWN":
        factors.append({"factor": "technical_trend", "state": "ADVERSE"})
    else:
        factors.append({"factor": "technical_trend", "state": "MIXED"})

    risk = regime.get("risk_overlay")
    factors.append(
        {
            "factor": "macro_risk_overlay",
            "state": "ADVERSE" if risk == "Risk_Off" else "SUPPORTIVE" if risk == "Risk_On" else "MIXED",
        }
    )

    fast_direction = fast.get("directional_state")
    fast_factor_state = (
        "SUPPORTIVE"
        if fast_direction == "BULLISH_INTRADAY"
        else "ADVERSE"
        if fast_direction == "BEARISH_INTRADAY"
        else "MIXED"
    )
    fast_factor = {
        "factor": "fast_market_intraday_proxy",
        "state": fast_factor_state,
        "directional_state": fast_direction,
        "directional_score": fast.get("directional_score"),
        "volatility_state": fast.get("volatility_state"),
        "volume_state": fast.get("volume_state"),
        "source_timestamp": raw_fast.get("source_timestamp"),
        "source_role": raw_fast.get("source_role"),
        "source_freshness": "CURRENT_PROXY" if fast else "STALE_OR_UNAVAILABLE",
        "actual_contract": False,
        "cme_realtime_claim": False,
        "core_scenario_score_input": False,
        "execution_price_input": False,
    }
    factors.append(fast_factor)

    if asset=="NG":
        weather=store.read("noaa","NOAA_WEEKLY_DEGREE_DAYS") or {}
        records={row.get("degree_day_type"):row for row in weather.get("records") or []}
        factors.append({"factor":"noaa_degree_days","state":"MIXED","hdd_weekly":(records.get("HDD") or {}).get("weekly_total"),
            "cdd_weekly":(records.get("CDD") or {}).get("weekly_total"),"source_role":weather.get("source_role"),
            "observation_period_end":weather.get("latest_observation_date"),"feedgas_claim":False})

    cftc = store.read("cftc", f"{asset}_CFTC_POSITIONING") or {}
    latest = (cftc.get("records") or [None])[-1]
    net = latest.get("net_pct_oi") if latest else None
    factors.append(
        {
            "factor": "cftc_positioning",
            "state": "SUPPORTIVE" if net is not None and net > 0 else "ADVERSE" if net is not None and net < 0 else "MIXED",
            "value": net,
        }
    )

    score_map = {"SUPPORTIVE": 1, "ADVERSE": -1, "MIXED": 0}
    # Intraday Binance proxy is a supplemental modifier, never the core score.
    score = sum(score_map[row["state"]] for row in factors if row["factor"] != "fast_market_intraday_proxy")
    state = "SUPPORTIVE_CONTEXT" if score >= 2 else "ADVERSE_CONTEXT" if score <= -2 else "MIXED_CONTEXT"

    research_bias = (frozen_strategy or {}).get("research_bias")
    research_direction = _strategy_direction(research_bias)
    fast_sign = 1 if fast_direction == "BULLISH_INTRADAY" else -1 if fast_direction == "BEARISH_INTRADAY" else 0
    alignment = (
        "UNAVAILABLE"
        if research_direction is None or not fast
        else "ALIGNS_WITH_FROZEN_RESEARCH_BIAS"
        if research_direction != 0 and fast_sign == research_direction
        else "CONFLICTS_WITH_FROZEN_RESEARCH_BIAS"
        if research_direction != 0 and fast_sign == -research_direction
        else "NEUTRAL_OR_MIXED"
    )
    action_modifier = (
        "INTRADAY_CONFIRMATION"
        if alignment == "ALIGNS_WITH_FROZEN_RESEARCH_BIAS"
        else "WAIT_OR_REDUCE_CONVICTION"
        if alignment == "CONFLICTS_WITH_FROZEN_RESEARCH_BIAS"
        else "NO_FAST_CONFIRMATION"
    )

    return {
        "status": "AUTOMATIC_OPERATIONAL_CONTEXT",
        "asset": asset,
        "ordinal_context": state,
        "factors": factors,
        "supplemental_fast_factor": fast_factor,
        "fast_market_overlay": fast or {
            "status": "STALE_OR_UNAVAILABLE",
            "source_timestamp": raw_fast.get("source_timestamp"),
            "source_role": raw_fast.get("source_role"),
            "actual_contract": False,
            "cme_realtime_claim": False,
        },
        "operational_strategy_modifier": {
            "frozen_research_bias": research_bias,
            "fast_directional_state": fast_direction,
            "alignment": alignment,
            "action_modifier": action_modifier,
            "trade_signal": None,
            "frozen_strategy_overridden": False,
        },
        "numeric_probability": None,
        "trade_signal": None,
        "frozen_strategy_overridden": False,
        "computed_at": datetime.now(timezone.utc).isoformat(),
        "limitations": [
            "운영용 서술 컨텍스트이며 Part 6C 예측확률 또는 Part 7 거래신호를 대체하지 않습니다.",
            "Binance TradFi 실시간/근실시간 proxy는 운영용 scenario 방향성 점수에는 반영되지만 CME 실제 계약가격·주문·손익 기준으로 사용하지 않습니다.",
            "검증되지 않은 확률이나 진입·손절·목표 가격을 생성하지 않습니다.",
        ],
    }

