import csv
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"analysis/integration/part5b1"


def rows(name):
    with (OUT/name).open(encoding="utf-8") as handle: return list(csv.DictReader(handle))


def test_required_outputs_and_handoff_guards():
    required={"production_component_status.csv","provider_registry.csv","asset_registry.csv","chart_registry.csv","macro_series_registry.csv","api_endpoint_inventory.csv","frontend_component_inventory.csv","team_runtime_audit.csv","part5b1_handoff.json","part5b1_manifest.json"}
    assert required<={p.name for p in OUT.iterdir()}
    h=json.loads((OUT/"part5b1_handoff.json").read_text())
    assert h["base_commit"]=="900c3f56b8ca3aa1f9865d41afd8f83bc45f8405"
    assert h["frozen_nq_modified"] is False
    assert h["numeric_scenario_probabilities_generated"] is False
    assert h["monthly_forecast_generated"] is False
    assert h["trade_recommendation_generated"] is False
    assert h["personal_path_violations"]==h["embedded_secret_violations"]==h["mock_market_production_violations"]==0


def test_registries_and_api_inventory():
    assets=rows("asset_registry.csv")
    assert {(r["asset_id"],r["micro_symbol"]) for r in assets}=={("NQ","MNQ"),("GC","MGC"),("SI","SIL"),("CL","MCL"),("NG","MNG")}
    assert all("futures options" in r["options_identity"] for r in assets)
    charts=rows("chart_registry.csv")
    assert all("CANDLE" not in r["chart_types_supported"] for r in charts if r["asset_or_macro_group"] in {"RATES","CREDIT","FX","VOLATILITY","MACRO"})
    endpoints={r["path"] for r in rows("api_endpoint_inventory.csv")}
    assert {"/api/v1/health","/api/v1/macro/regime","/api/v1/charts/registry","/api/v1/system/status"}<=endpoints


def test_manifest_does_not_include_generated_market_data():
    manifest=json.loads((OUT/"part5b1_manifest.json").read_text())
    assert all(not x["path"].startswith("data/") for x in manifest["implementation_sources"])
