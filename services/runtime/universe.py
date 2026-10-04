"""Runtime-only current Nasdaq-100 dashboard universe refresh.

The tracked Part 2 universe is never overwritten.  Official Nasdaq membership is
preferred by the existing provider; a QQQ holdings proxy remains explicitly labelled
when official membership cannot be acquired.
"""
from __future__ import annotations

import csv
import json
import os
from datetime import date, datetime, timezone
from pathlib import Path

from services.api.registry import ROOT
from services.runtime.store import RuntimeStateStore
from src.nq.part2_audit import load_part2_config
from src.nq.providers.ndx_universe import NasdaqUniverseProvider


DATASET_ID = "CURRENT_NDX_UNIVERSE"


def refresh_current_universe() -> dict:
    config = load_part2_config()
    provider = NasdaqUniverseProvider(
        config["universe"]["official_url"],
        fallback_url=config["universe"]["official_html_fallback_url"],
        proxy_url=config["alpha_vantage"]["base_url"],
        alpha_vantage_api_key=os.getenv("ALPHAVANTAGE_API_KEY", ""),
    )
    as_of = datetime.now(timezone.utc).date()
    frame = provider.fetch(as_of)
    if frame.empty:
        raise ValueError("CURRENT_NDX_UNIVERSE_EMPTY")
    retrieved = datetime.now(timezone.utc).isoformat()
    role = str(frame.iloc[0].get("source_role") or "UNKNOWN_CURRENT_UNIVERSE")
    return {
        "schema_version": "1.0",
        "dataset_id": DATASET_ID,
        "provider": str(frame.iloc[0].get("source") or "Nasdaq/QQQ universe provider"),
        "source_role": role,
        "official_membership_claim": role != "PROXY_QQQ_HOLDINGS",
        "historical_research_allowed": False,
        "current_dashboard_allowed": True,
        "as_of_date": str(frame.iloc[0].get("as_of_date") or as_of.isoformat()),
        "retrieved_at": retrieved,
        "last_successful_update": retrieved,
        "constituent_count": int(len(frame)),
        "records": json.loads(frame.to_json(orient="records", date_format="iso")),
        "notes": (
            "Current dashboard universe only. Historical membership research remains blocked."
        ),
    }


def _tracked_fallback() -> list[dict]:
    path = ROOT / "analysis/nq/results/part2/current_ndx_universe.csv"
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def current_universe_payload(store: RuntimeStateStore | None = None) -> dict:
    store = store or RuntimeStateStore()
    runtime = store.read("universe", DATASET_ID)
    if runtime and runtime.get("records"):
        return runtime
    rows = _tracked_fallback()
    role = rows[0].get("source_role") if rows else None
    return {
        "schema_version": "1.0",
        "dataset_id": DATASET_ID,
        "provider": rows[0].get("source") if rows else None,
        "source_role": role,
        "official_membership_claim": bool(role and role != "PROXY_QQQ_HOLDINGS"),
        "historical_research_allowed": False,
        "current_dashboard_allowed": True,
        "as_of_date": rows[0].get("as_of_date") if rows else None,
        "retrieved_at": rows[0].get("retrieved_at") if rows else None,
        "last_successful_update": None,
        "constituent_count": len(rows),
        "records": rows,
        "record_origin": "TRACKED_CURRENT_DASHBOARD_FALLBACK",
    }


def current_universe_records(store: RuntimeStateStore | None = None) -> list[dict]:
    return current_universe_payload(store).get("records") or []
