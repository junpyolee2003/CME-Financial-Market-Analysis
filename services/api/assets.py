"""Common asset-state construction without recommendations or fake quotes."""
from __future__ import annotations

import json

from .providers import option_status
from .registry import ASSETS, ROOT


def asset_payload(asset_id: str) -> dict | None:
    asset=next((a for a in ASSETS if a.asset_id==asset_id.upper()),None)
    if asset is None: return None
    historical={"status":"AVAILABLE_READ_ONLY","symbol":asset.auxiliary_research_symbol,"source_role":"CONTINUOUS_RESEARCH_SERIES","live_current_claim":False,
                "warning_ko":"보조 연속선물 연구 자료이며 실제 현재 계약 시세가 아닙니다."}
    if asset.asset_id == "NQ":
        status=json.loads((ROOT/"analysis/nq/results/part4/pass2/technical_current_operational_status.json").read_text(encoding="utf-8"))
        historical.update({"snapshot_as_of":status["historical_research_snapshot_as_of"],"freshness_status":status["freshness_status"],"operational_status":status["operational_status"]})
    return {"identity":asset.model_dump(),"current_state":{"status":"PROVIDER_REQUIRED","price":None,"change":None,"event_time":None,
            "message_ko":"현재 실제 계약 시세 공급자 미연결","historical_or_current":"UNAVAILABLE","freshness_status":"UNAVAILABLE"},
            "historical_research":historical,
            "options":option_status(asset.asset_id),
            "sections":{"overview":"COMMON_SHELL_READY","fundamentals":"PART5B2_INTEGRATION_PENDING","technical":"PART5B2_INTEGRATION_PENDING",
                "curve_positioning":"PART5B2_INTEGRATION_PENDING","cross_asset":"PART5B2_INTEGRATION_PENDING","historical_evidence":"READ_ONLY_ADAPTER_PENDING",
                "scenario":"PART6_VALIDATION_PENDING","monthly_outlook":"PART6_VALIDATION_PENDING","strategy":"PART7_PENDING"}}
