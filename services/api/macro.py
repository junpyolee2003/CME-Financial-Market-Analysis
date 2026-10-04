"""Read-only adapters for frozen macro artifacts; this module never refits."""
from __future__ import annotations

import csv
import hashlib
import json
from functools import lru_cache
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from .contracts import DataEnvelope, ErrorCode, FreshnessStatus, SafeError, ScalarPoint
from .freshness import label_ko, observed_delay_seconds
from .registry import MACRO_SERIES, ROOT, MacroSeriesSpec, macro_path
from services.runtime.store import RuntimeStateStore

BASELINE_DIR = ROOT / "analysis/snapshots/dashboard_baseline_v1"
REGIME_PATH = BASELINE_DIR / "macro_regime_snapshot.csv"
MACRO_PATH = BASELINE_DIR / "macro_state_snapshot.csv"
VERIFY_PATH = BASELINE_DIR / "verification.json"
BASELINE_MANIFEST_PATH = BASELINE_DIR / "manifest.json"
REQUIRED_BASELINE_PATHS = (REGIME_PATH, MACRO_PATH, VERIFY_PATH, BASELINE_MANIFEST_PATH)


def verify_tracked_baseline() -> dict:
    """Verify compact immutable inputs without consulting runtime/cache paths."""
    manifest=json.loads(BASELINE_MANIFEST_PATH.read_text(encoding="utf-8"))
    if not manifest.get("frozen") or not manifest.get("immutable"):
        raise RuntimeError("Tracked dashboard baseline is not declared immutable")
    for artifact in manifest["artifacts"]:
        path=BASELINE_DIR/artifact["path"]
        if path.parent != BASELINE_DIR or not path.is_file():
            raise RuntimeError("Tracked dashboard baseline artifact is missing")
        if hashlib.sha256(path.read_bytes()).hexdigest()!=artifact["sha256"]:
            raise RuntimeError("Tracked dashboard baseline checksum mismatch")
    return manifest


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _dt(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _num(value: str | None) -> float | None:
    try:
        return float(value) if value not in {None, "", "."} else None
    except (TypeError, ValueError):
        return None


def regime_payload() -> dict:
    baseline_manifest=verify_tracked_baseline()
    regime_rows = _rows(REGIME_PATH)
    latest = regime_rows[-1]
    macro = _rows(MACRO_PATH)[-1]
    verified = json.loads(VERIFY_PATH.read_text(encoding="utf-8"))
    effective = _dt(latest["Date"])
    recorded = _dt(verified["recorded_at"])
    agreement = latest["Engine_Agreement"].lower() == "true"
    return {
        "schema_version":"1.0", "source_mode":"FROZEN_RECONSTRUCTED_BASELINE", "record_kind":"FROZEN_VALIDATED_BASELINE",
        "refit_performed":False, "current_candidate":None, "final_regime":latest["Final_Regime"],
        "statistical_regime":latest["KMeans_Macro_Regime"], "economic_regime":latest["Economic_Engine_Regime"],
        "risk_overlay":latest["Risk_Overlay"], "confidence":_num(latest["Final_Confidence"]), "evidence_state":"ENGINE_AGREEMENT" if agreement else "MIXED",
        "effective_date":effective.isoformat(), "recorded_at":recorded.isoformat(), "freshness_status":"AUXILIARY", "freshness_label_ko":"보조 데이터",
        "data_status":latest["Data_Status"], "immutable_source":str(REGIME_PATH.relative_to(ROOT)),
        "baseline_snapshot_id":baseline_manifest["snapshot_id"], "model_version":baseline_manifest["model_version"],
        "history":[{"effective_date":row["Date"],"final_regime":row["Final_Regime"],"statistical_regime":row["KMeans_Macro_Regime"],
            "economic_regime":row["Economic_Engine_Regime"],"risk_overlay":row["Risk_Overlay"],"confidence":_num(row["Final_Confidence"]),"data_status":row["Data_Status"]} for row in regime_rows],
        "macro_state":{k:_num(macro.get(k)) for k in ["Growth_Momentum","Inflation_Momentum","Financial_Tightness_State","2s10s_Level"]},
    }


def explanation_payload() -> dict:
    r = regime_payload(); m = r["macro_state"]
    growth = "개선" if (m["Growth_Momentum"] or 0) > 0 else "둔화"
    inflation = "둔화" if (m["Inflation_Momentum"] or 0) < 0 else "상승"
    mixed = r["confidence"] is None or r["confidence"] < 0.35
    return {
        "headline_ko":f"현재 동결 기준 레짐: {r['final_regime']}",
        "summary_ko":f"성장 모멘텀은 {growth}, 물가 모멘텀은 {inflation}로 관측됩니다. " + ("신뢰도가 낮아 혼재 상태로 해석합니다." if mixed else "두 엔진의 일치 여부를 함께 확인해야 합니다."),
        "growth_state":growth, "inflation_state":inflation, "employment_state":"가용 계열별 확인 필요",
        "rates_state":"수익률곡선과 실질금리 병행 관찰", "financial_conditions_state":"혼재", "market_risk_state":r["risk_overlay"],
        "key_supporting_series":["Growth_Momentum","Inflation_Momentum","T10Y2Y","DFII10"],
        "key_conflicting_series":[] if r["evidence_state"] == "ENGINE_AGREEMENT" else ["statistical_regime","economic_regime"],
        "limitations":["2026-09-23 부분월 재구성 스냅샷이며 실시간 예측 기록이 아닙니다.","대시보드 시작 시 모델을 재학습하거나 재산출하지 않습니다.","설명은 결정론적 템플릿이며 인과관계를 주장하지 않습니다."],
    }


def overview_payload() -> dict:
    from services.integration.live_analysis import operational_regime_overlay
    r=regime_payload()
    live=operational_regime_overlay()
    store=RuntimeStateStore()
    fast=[]
    for asset in ("NQ","GC","SI","CL","NG"):
        row=store.read("fast_market",f"{asset}_FAST_MARKET_OVERLAY") or {}
        fast.append({
            "asset":asset,
            "status":"READY" if row else "AWAITING_FAST_MARKET_REFRESH",
            "directional_state":row.get("directional_state"),
            "directional_score":row.get("directional_score"),
            "volatility_state":row.get("volatility_state"),
            "volume_state":row.get("volume_state"),
            "source_timestamp":row.get("source_timestamp"),
            "source_role":row.get("source_role","REALTIME_TRADFI_PROXY_NOT_CME"),
            "actual_contract":False,
            "cme_realtime_claim":False,
        })
    explanation=explanation_payload()
    return {"regime":r,"operational_regime":live,"explanation":explanation,"blocks":[
        {"id":"growth","label_ko":"성장","state":explanation["growth_state"]},
        {"id":"inflation","label_ko":"물가","state":explanation["inflation_state"]},
        {"id":"employment","label_ko":"고용","state":"계열별 확인"},{"id":"rates","label_ko":"금리","state":"곡선 병행 관찰"},
        {"id":"financial_conditions","label_ko":"금융여건","state":"혼재"},{"id":"market_risk","label_ko":"시장위험","state":live.get("risk_overlay",r["risk_overlay"])}],
        "fast_market_context":fast,
        "transmission":transmission_contracts()}


def series_registry_payload() -> list[dict]:
    interval=lambda s:{"DAILY":["1D"],"EOD":["1D"],"WEEKLY":["1W"],"MONTHLY":["1M"],"QUARTERLY":["3M"]}.get(s.cadence,[])
    store=RuntimeStateStore()
    def runtime_record(spec: MacroSeriesSpec):
        if spec.provider_id=="fred": return store.read("fred",spec.dataset_id)
        if spec.dataset_id=="DXY": return store.read("yahoo","DXY")
        # ES_AUX/HG_AUX remain explicit frozen comparison datasets. Their
        # separately stored market/ES_AUTO_AUX and market/HG_AUTO_AUX records
        # are consumed only by current cross-asset analysis.
        return None
    return [{"dataset_id":s.dataset_id,"display_name_ko":s.display_name_ko,"display_name_en":s.display_name_en,"group":s.group,
             "provider_id":s.provider_id,"source_role":s.source_role,"update_cadence":s.cadence,"production_readiness":s.production_readiness,
             "chart_type":"LINE","available_intervals":interval(s) if (macro_path(s) or runtime_record(s)) else [],"intraday_available":False,
             "capabilities":{"period_selection":True,"comparison":True,"normalized_comparison":True,"regime_overlay":True},
             "data_available":macro_path(s) is not None or runtime_record(s) is not None,
             "current_runtime_available":runtime_record(s) is not None,
             "current_classification":"PROVIDER_REQUIRED" if s.provider_id=="eodhd" else "SOURCE_GAP" if s.provider_id=="manual" else "AUTO" if runtime_record(s) else "FROZEN" if macro_path(s) else "SOURCE_GAP",
             "tracked_fallback_only":runtime_record(s) is None and macro_path(s) is not None} for s in MACRO_SERIES]


@lru_cache(maxsize=128)
def _points(spec: MacroSeriesSpec) -> list[ScalarPoint]:
    path=macro_path(spec)
    if not path: return []
    rows=_rows(path); points=[]
    for row in rows:
        date_value=row.get("date") or row.get("Date") or row.get("DATE")
        value=_num(row.get("value") or row.get("Close") or row.get("CLOSE") or row.get(spec.symbol))
        if date_value and value is not None:
            points.append(ScalarPoint(event_time=datetime.combine(datetime.fromisoformat(date_value).date(),time(),tzinfo=timezone.utc),value=value))
    return points


def series_envelope(dataset_id: str) -> DataEnvelope:
    match=next((s for s in MACRO_SERIES if s.dataset_id==dataset_id),None)
    now=datetime.now(timezone.utc)
    if match is None:
        return DataEnvelope(dataset_id=dataset_id,component_id="macro_series",category="MACRO_SERIES",provider="unknown",source_role="UNKNOWN",source_tier="UNKNOWN",
            event_time=None,received_at=None,computed_at=now,last_successful_update=None,last_update_attempt=now,declared_delay_seconds=None,observed_delay_seconds=None,
            freshness_status=FreshnessStatus.UNAVAILABLE,freshness_label_ko=label_ko(FreshnessStatus.UNAVAILABLE),entitlement_status="NOT_APPLICABLE",data_quality_status="NO_DATA",
            validation_status="UNAVAILABLE",historical_or_current="UNAVAILABLE",pit_status="NOT_ASSESSED",lookahead_status="NOT_ASSESSED",production_readiness="REJECTED",
            error_state=SafeError(code=ErrorCode.NO_DATA,message_ko="등록되지 않은 데이터셋입니다."))
    store=RuntimeStateStore()
    operational=store.read("fred",match.dataset_id) if match.provider_id=="fred" else store.read("yahoo","DXY") if match.dataset_id=="DXY" else None
    points=[ScalarPoint(event_time=datetime.combine(datetime.fromisoformat(row["observation_date"]).date(),time(),tzinfo=timezone.utc),value=row["value"]) for row in operational.get("observations",[])] if operational else _points(match)
    latest=points[-1].event_time if points else None
    received=_dt(operational["last_successful_update"]) if operational else None
    cadence_days={"DAILY":5,"EOD":5,"WEEKLY":14,"MONTHLY":65,"QUARTERLY":140}.get(match.cadence,5)
    # Source observation age and collection age are distinct. A recent fetch is not a new observation.
    status=(FreshnessStatus.CURRENT_SCHEDULED if latest and now-latest<=timedelta(days=cadence_days) and now-received<=timedelta(days=2) else FreshnessStatus.STALE) if received else (FreshnessStatus.AUXILIARY if points else FreshnessStatus.UNAVAILABLE)
    if operational and match.provider_id=="yahoo" and status==FreshnessStatus.CURRENT_SCHEDULED: status=FreshnessStatus.AUXILIARY
    return DataEnvelope(dataset_id=match.dataset_id,component_id="macro_series",category=match.group,payload={"points":[p.model_dump(mode="json") for p in points],"chart_type":"LINE","regime_overlay_metadata":{"available":True,"source":"frozen regime history"}},
        provider=match.provider_id,source_role=operational.get("source_role","CURRENT_OPERATIONAL_OFFICIAL") if operational else "FROZEN_TRACKED_RESEARCH" if points and match.provider_id!="fred" else match.source_role,source_tier="RUNTIME_ATOMIC_STORE" if operational else "GOVERNED_REPOSITORY",event_time=latest,received_at=received,computed_at=now,last_successful_update=received or latest,last_update_attempt=received,
        declared_delay_seconds=None,observed_delay_seconds=observed_delay_seconds(latest,now=now),freshness_status=status,freshness_label_ko=label_ko(status),entitlement_status="NOT_REQUIRED",
        data_quality_status="AVAILABLE" if points else "NO_DATA",validation_status="NORMALIZED_OPERATIONAL" if operational else "READ_ONLY_GOVERNED",historical_or_current="CURRENT" if operational else ("HISTORICAL_RESEARCH" if points else "UNAVAILABLE"),
        pit_status="CURRENT_VINTAGE_UNLESS_ALFRED",lookahead_status="NO_FUTURE_DATA_IN_PAYLOAD",production_readiness="AUTOMATED_OPERATIONAL" if operational else ("TRACKED_BASELINE_ONLY" if points else match.production_readiness),
        error_state=None if points else SafeError(code=ErrorCode.NO_DATA,message_ko="현재 저장된 계열이 없습니다."))


def transmission_contracts() -> list[dict]:
    items=[("DFII10","높은 실질금리","GC","실질 할인율과 금 보유 기회비용의 역사적 관계를 설명합니다.","RESEARCH_AVAILABLE"),
           ("DFII10","높은 실질금리","NQ","장기 성장자산 할인율 경로의 역사적 연관성을 설명합니다.","RESEARCH_AVAILABLE"),
           ("DXY","달러 강세","SI","달러 표시 금속 가격과의 역사적 동행 관계를 설명합니다.","RESEARCH_AVAILABLE"),
           ("growth","성장 혼재","CL","수요 기대 경로를 설명하되 재고·공급 요인을 별도로 봅니다.","PARTIAL"),
           ("weather_and_growth","별도 확인","NG","거시 환경은 날씨·저장·LNG 요인과 함께 해석합니다.","PARTIAL")]
    return [{"driver":d,"current_state":s,"affected_asset":a,"historical_evidence_status":e,"mechanism_description_ko":m,"confidence_status":"DESCRIPTIVE_ONLY","causal_claim_allowed":False} for d,s,a,m,e in items]
