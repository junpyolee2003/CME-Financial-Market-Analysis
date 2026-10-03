"""Tracked-contract runtime adapter. Never loads research models or OOS rows."""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from services.api.registry import ROOT

MODEL = "analysis/modeling/part6c"
STRATEGY = "analysis/strategy/part7"
TITLE = "CME 모의투자 대회용 대시보드"


@lru_cache(maxsize=1)
def verify_contracts():
    hashes = {}
    for folder, name in (("analysis/modeling/part6b", "part6b_manifest.json"), (MODEL, "part6c_manifest.json"), (STRATEGY, "part7_manifest.json")):
        manifest = json.loads((ROOT / folder / name).read_text(encoding="utf-8"))
        for relative, expected in manifest["tracked_output_hashes"].items():
            path = ROOT / relative
            if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise RuntimeError("동결 계약 검증 실패: " + relative)
            hashes[relative] = expected
    return hashes


def contract(folder, name):
    verify_contracts()
    return json.loads((ROOT / folder / name).read_text(encoding="utf-8"))


def records(relative, asset=None):
    with (ROOT / relative).open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return [row for row in rows if asset is None or row.get("asset") == asset]


def provenance(as_of, source, now=None):
    now = now or datetime.now(timezone.utc)
    stamp = datetime.fromisoformat(as_of.replace("Z", "+00:00")) if as_of else None
    age = max(0, (now - stamp).total_seconds()) if stamp else None
    days = (now.astimezone(ZoneInfo("Asia/Seoul")).date() - stamp.astimezone(ZoneInfo("Asia/Seoul")).date()).days if stamp else None
    return {"source": source, "source_role": "FROZEN_RESEARCH_CONTRACT", "source_timestamp": as_of,
            "received_at": None, "age_seconds": age, "calendar_age_days": days,
            "freshness_status": "UNAVAILABLE" if days is None else "STALE" if days > 5 else "AGING" if days > 2 else "FRESH",
            "realtime_claim": False, "data_class": "FROZEN_RESEARCH"}


def forecast(asset):
    data = contract(MODEL, "dashboard_model_contract.json")
    item = next((x for x in data["assets"] if x["asset"] == asset.upper()), None)
    if item is None: return None
    item["provenance"] = {**data["model_provenance"], **provenance(item["forecast_as_of"], MODEL)}
    item["monthly_states"] = records(f"{MODEL}/market_state_probabilities.csv", asset.upper())
    for target, component in item["selected_component_by_target"].items():
        component["horizon_label"] = "MONTHLY_APPROXIMATION_HORIZON" if target == "20D" else target
    return item


def strategy(asset, now=None):
    item = next((x for x in contract(STRATEGY, "current_strategy_snapshot.json")["assets"] if x["asset"] == asset.upper()), None)
    if item is None: return None
    item["provenance"] = provenance(item["forecast_as_of"], STRATEGY, now)
    item["frozen_execution_status"] = item["execution_status"]
    item["freshness_status"] = item["provenance"]["freshness_status"]
    blockers = set(item["blocker_reasons"])
    if item["freshness_status"] == "STALE": blockers.add("DATA_STALE")
    # The current runtime has no entitled exact-futures quote or verified selected contract.
    blockers.update(["REFERENCE_PRICE_PROVIDER_REQUIRED", "CONTRACT_SPEC_REQUIRED", "ACCOUNT_EQUITY_REQUIRED"])
    item["blocker_reasons"] = sorted(blockers)
    item["execution_status"] = "MULTIPLE_BLOCKERS" if len(blockers) > 1 else next(iter(blockers))
    for field in ("trade_action", "entry_price", "stop_price", "base_target_price", "extended_target_price", "contract_quantity"):
        item[field] = None
    item["non_overlapping_diagnostics"] = records(f"{STRATEGY}/non_overlapping_strategy_audit.csv", asset.upper())
    return item


def evidence(asset):
    return {"feature_decisions": records("analysis/modeling/part6b/feature_decisions.csv", asset),
            "family_decisions": records("analysis/modeling/part6b/family_decisions.csv", asset),
            "model_components": records(f"{MODEL}/final_target_components.csv", asset),
            "cross_asset": [r for r in records("analysis/modeling/part6b/cross_asset_validation.csv") if asset in (r["left_series"], r["right_series"])],
            "source_role": "FROZEN_PRE2026_RESEARCH", "causal_claim": False}


def models():
    return {"packages": records(f"{MODEL}/final_model_registry.csv"),
            "provenance": contract(MODEL, "dashboard_model_contract.json")["model_provenance"],
            "contract_hashes": verify_contracts(), "asset_status":[{"asset":a,"forecast_as_of":forecast(a)["forecast_as_of"],"provenance":forecast(a)["provenance"],"limitations":forecast(a)["limitations"]} for a in ["NQ","GC","SI","CL","NG"]], "model_fitting_performed": False,
            "2026_outcomes_used": False}


def portfolio():
    return contract(STRATEGY, "portfolio_risk_snapshot.json")
