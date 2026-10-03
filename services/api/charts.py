"""Chart and drawing schema registries; calculations remain in Python engines."""
from __future__ import annotations

from .registry import INDICATORS, asset_chart_registry, macro_chart_registry


def chart_registry_payload() -> dict:
    return {"datasets":[d.model_dump(mode="json") for d in macro_chart_registry()+asset_chart_registry()],
            "indicators":[i.model_dump(mode="json") for i in INDICATORS],
            "drawing_contract":{"source_classes":["SYSTEM_GENERATED","USER_GENERATED"],"drawing_types":["trendline","horizontal_line","vertical_line","parallel_channel","fibonacci","rectangle","measurement","text"],
                "persistent_implementation_status":"SCHEMA_ONLY"},
            "bar_contract":{"fields":["dataset_id","asset","symbol","contract","interval","event_time","open","high","low","close","volume","provider","source_role","freshness_status","is_actual_contract","is_continuous_research_series","data_quality_status"],"fake_ohlc_allowed":False}}
