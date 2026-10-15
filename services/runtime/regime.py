"""Automatic operational macro-regime refresh over the frozen v2 baseline.

The operator pipeline verifies the frozen 2009-11 through 2025-12 calibration matrix
before extending current observations.  New 2026 observations are never added to the
calibration sample.  When a required external input is unavailable, the last successful
operational regime is retained and the lightweight runtime overlay remains a fallback.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import os

import pandas as pd

from src.dashboard.common import load_config, read_json
from src.dashboard.jobs import refresh
from services.runtime.store import RuntimeStateStore

DATASET_ID = "CURRENT_OPERATIONAL_REGIME"


def _manual_input_status() -> dict:
    """Report governed manual PMI age without claiming official automation."""
    root=Path(__file__).resolve().parents[2]
    update_path=root/"data/manual/pmi_manual_updates.csv"
    sources={
        "ISM_MFG": (root/"data/raw/manual/PMI_Manufacturing_VSCode_Clean.xlsx","ISM_Manufacturing_PMI"),
        "ISM_SVC": (root/"data/raw/manual/PMI_Services_VSCode_Clean.xlsx","ISM_Services_PMI"),
    }
    updates=pd.read_csv(update_path,encoding="utf-8-sig") if update_path.is_file() else pd.DataFrame()
    output={}
    now=datetime.now(timezone.utc)
    for dataset_id,(path,column) in sources.items():
        dates=[]
        if path.is_file():
            frame=pd.read_excel(path,sheet_name="VSCode_Clean",usecols=["Date",column])
            dates.extend(pd.to_datetime(frame.loc[frame[column].notna(),"Date"],errors="coerce").dropna().tolist())
        if not updates.empty and column in updates and "Date" in updates:
            dates.extend(pd.to_datetime(updates.loc[pd.to_numeric(updates[column],errors="coerce").notna(),"Date"],errors="coerce").dropna().tolist())
        latest=max(dates).date() if dates else None
        age=(now.date()-latest).days if latest else None
        output[dataset_id]={"classification":"SOURCE_GAP","manual_input_as_of":latest.isoformat() if latest else None,
            "input_age_days":age,"blocking_validated_regime":latest is None or age>75,
            "official_automatic_source":"NOT_ROBUSTLY_AVAILABLE"}
    return output


def operational_input_blockers() -> dict:
    return {
        "move": {"classification":"PROVIDER_REQUIRED","configured":bool(os.getenv("EODHD_API_KEY")),"required_entitlement":"EODHD MOVE.INDX subscription"},
        "ism": _manual_input_status(),
    }


def _latest_successful_summary(config: dict) -> dict | None:
    pointer = read_json(config["cache_root"] / "last_regime.json", {})
    run_id = pointer.get("run_id")
    if not run_id:
        return None
    summary = read_json(config["cache_root"] / "runs" / run_id / "regime" / "summary.json", None)
    if not isinstance(summary, dict) or summary.get("status") != "ok":
        return None
    return summary


def normalize_operational_summary(summary: dict, *, refresh_status: str) -> dict:
    latest = summary.get("latest") or {}
    recorded = summary.get("recorded_at") or datetime.now(timezone.utc).isoformat()
    retained=refresh_status.startswith("RETAINED") or refresh_status.startswith("DISCOVERED")
    return {
        "schema_version": "1.0",
        "dataset_id": DATASET_ID,
        "provider": "Frozen macro regime v2 operational pipeline",
        "source_role": "FROZEN_CALIBRATION_CURRENT_INFERENCE",
        "source_mode": "FROZEN_V2_OPERATIONAL_EXTENSION",
        "historical_or_current": "CURRENT_OPERATIONAL_STATE",
        "baseline_id": summary.get("baseline_id"),
        "baseline_verified": bool(summary.get("baseline_verified")),
        "calibration_rows": summary.get("calibration_rows"),
        "calibration_sample_unchanged": bool(summary.get("training_unchanged")),
        "new_data_fit_performed": False,
        "runtime_recalibration_on_frozen_sample": True,
        "requested_as_of": summary.get("requested_as_of"),
        "effective_date": summary.get("effective_date"),
        "recorded_at": recorded,
        "retrieved_at": recorded,
        "last_successful_update": recorded,
        "refresh_status": refresh_status,
        "operational_mode": "RETAINED_LAST_VALIDATED" if retained else "VALIDATED_OPERATIONAL_EXTENSION",
        "final_regime": latest.get("Final_Regime"),
        "statistical_regime": latest.get("KMeans_Macro_Regime"),
        "economic_regime": latest.get("Economic_Engine_Regime"),
        "risk_overlay": latest.get("Risk_Overlay"),
        "confidence": latest.get("Final_Confidence"),
        "evidence_state": latest.get("Data_Status"),
        "freshness_status": "CURRENT_SCHEDULED",
        "current_input_blockers": operational_input_blockers(),
        "realtime_claim": False,
        "limitations": [
            "2009-11~2025-12 보정표본과 동결 모델 정의를 매 실행 검증한 뒤 최신 시점만 산출합니다.",
            "실행 시 K-means는 동일한 동결 보정표본으로 재현되며 2026 관측은 학습표본에 추가되지 않습니다.",
            "필수 MOVE/ISM/빈티지 입력이 실패하면 새 레짐을 만들지 않고 마지막 정상 결과를 보존합니다.",
        ],
    }


def latest_operational_regime(store: RuntimeStateStore | None = None) -> dict | None:
    store = store or RuntimeStateStore()
    runtime = store.read("regime", DATASET_ID)
    if runtime:
        return runtime
    try:
        config = load_config()
        summary = _latest_successful_summary(config)
    except Exception:
        return None
    return normalize_operational_summary(summary, refresh_status="DISCOVERED_LAST_GOOD") if summary else None


def refresh_operational_regime(store: RuntimeStateStore | None = None) -> dict:
    store = store or RuntimeStateStore()
    config = load_config()
    as_of = datetime.now(timezone.utc).date()
    prior = _latest_successful_summary(config)
    try:
        code = refresh(config, as_of, kind="provisional")
    except Exception as exc:
        current = _latest_successful_summary(config) or prior
        if current:
            payload = normalize_operational_summary(
                current,
                refresh_status=f"RETAINED_LAST_GOOD_AFTER_{type(exc).__name__}",
            )
            payload["freshness_status"] = "STALE"
            payload["last_attempt"] = datetime.now(timezone.utc).isoformat()
            payload["error_type"] = type(exc).__name__
            return payload
        raise
    current = _latest_successful_summary(config)
    if code == 0 and current:
        return normalize_operational_summary(current, refresh_status="SUCCESS")
    # The dashboard worker returns code=1 if *any* auxiliary dataset or
    # non-model ALFRED series failed.  The verified 31-input model may still
    # have produced and published a fresh valid regime in this same run.
    # Such a result is PARTIAL, not a stale copy of yesterday's good model.
    latest_id = read_json(config["cache_root"] / "latest.json", {}).get("run_id")
    if (current and latest_id and current.get("run_id") == latest_id
            and (prior is None or prior.get("run_id") != latest_id)):
        payload = normalize_operational_summary(current, refresh_status="SUCCESS_MODEL_PARTIAL_COLLECTOR")
        payload["collection_status"] = "PARTIAL_AUXILIARY_SOURCES"
        return payload
    if current:
        payload = normalize_operational_summary(current, refresh_status="RETAINED_LAST_GOOD_AFTER_PARTIAL_REFRESH")
        payload["freshness_status"] = "STALE"
        payload["last_attempt"] = datetime.now(timezone.utc).isoformat()
        return payload
    raise RuntimeError("OPERATIONAL_REGIME_REFRESH_BLOCKED_NO_LAST_GOOD")
