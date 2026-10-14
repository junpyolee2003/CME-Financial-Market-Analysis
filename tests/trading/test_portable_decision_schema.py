"""Portable competition decision contract: fail-closed validation examples.

This validates ONLY offline JSON records, never sends/authorizes orders.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

jsonschema = pytest.importorskip("jsonschema")

SCHEMA_FILE = Path(__file__).resolve().parents[2] / "docs" / "competition2026" / "decision.schema.json"
SCHEMA = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
VALIDATOR = jsonschema.Draft202012Validator(SCHEMA)


def _base() -> dict:
    return {
        "schema_version": "1.0.0",
        "decision_id": "test-mnqz26-20261015-0001",
        "decision_at_utc": "2026-10-15T00:00:00Z",
        "mode": "RESEARCH",
        "contract": "MNQZ26",
        "market_data": {
            "source_role": "ACTUAL_CME_CONTRACT_DELAYED_HISTORY",
            "provider": "MOCKED_ACTUAL_CONTRACT_HISTORY",
            "quote_at_utc": "2026-10-15T00:00:00Z",
            "last_completed_bar_at_utc": "2026-10-14T23:55:00Z",
            "completed_bar": True,
            "actual_contract": True,
            "freshness_verified": False,
            "price": 30000.25,
            "lag_seconds": None,
        },
        "macro_context": {
            "status": "RESEARCH_ONLY",
            "regime_label": "UNKNOWN",
            "observed_as_of_utc": None,
            "event_gate_status": "UNKNOWN",
            "pit_verified": False,
        },
        "strategy": {
            "strategy_id": "baseline-breakout",
            "revision": "v0-mock",
            "selector_version": "v0",
            "approved_revision": False,
            "candidate_research_only": True,
        },
        "signal": {
            "side": "FLAT",
            "reason_code": "RESEARCH_ONLY_NOT_READY",
            "quantity": 0,
            "stop_price": None,
            "target_price": None,
        },
        "risk": {
            "broker_demo_verified": False,
            "broker_positions_reconciled": False,
            "working_orders_reconciled": False,
            "protective_exit_capability_verified": False,
            "single_execution_owner": False,
            "one_time_user_armed": False,
            "hard_stop_active": True,
            "blockers": ["ACCOUNT_NOT_VERIFIED"],
        },
        "provenance": {
            "repo_commit": "0" * 40,
            "data_revision": "mock-fixture-20261015",
            "backtest_status": "NOT_VALIDATED",
            "workflow_runtime": "SHADOW_PARITY",
        },
        "execution_permitted": False,
    }


def _ready() -> dict:
    example = _base()
    example["mode"] = "COMPETITION_DEMO"
    example["market_data"].update(source_role="ACTUAL_CME_CONTRACT_REALTIME", freshness_verified=True)
    example["macro_context"].update(status="READY", event_gate_status="PASS", pit_verified=True)
    example["strategy"].update(approved_revision=True, candidate_research_only=False)
    example["signal"].update(side="LONG", quantity=1, reason_code="VALIDATED_CANDIDATE",
                             stop_price=29990.0, target_price=30020.0)
    example["risk"].update(broker_demo_verified=True, broker_positions_reconciled=True,
                           working_orders_reconciled=True, protective_exit_capability_verified=True,
                           single_execution_owner=True, one_time_user_armed=True,
                           hard_stop_active=False, blockers=[])
    example["provenance"]["backtest_status"] = "PASSED_OOS"
    example["execution_permitted"] = True
    return example


def _valid(candidate: dict) -> bool:
    return VALIDATOR.is_valid(candidate)


def test_schema_itself_is_valid():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    assert SCHEMA["properties"]["execution_permitted"]["default"] is False


def test_unready_flat_record_is_valid_non_execution():
    record = _base()
    assert _valid(record)
    assert record["execution_permitted"] is False


def test_research_candidate_can_be_a_non_executing_long_or_proxy_record():
    record = _base()
    record["signal"].update(side="LONG", quantity=1)
    assert _valid(record)
    record["market_data"]["source_role"] = "REALTIME_TRADFI_PROXY_NOT_CME"
    record["market_data"]["actual_contract"] = False
    assert _valid(record)
    assert record["execution_permitted"] is False


def test_invalid_contract_or_premature_execution_rejected():
    record = _base()
    record["contract"] = "QQQUSDT"
    assert not _valid(record)
    record = _base()
    record["execution_permitted"] = True
    assert not _valid(record)


def test_proposed_enabled_record_requires_every_gate():
    candidate = _ready()
    assert _valid(candidate)  # Valid JSON is STILL not an order authorization.
    for path, field, value in [
        ("market_data", "source_role", "REALTIME_TRADFI_PROXY_NOT_CME"),
        ("market_data", "freshness_verified", False),
        ("macro_context", "event_gate_status", "UNKNOWN"),
        ("strategy", "approved_revision", False),
        ("risk", "broker_positions_reconciled", False),
        ("risk", "protective_exit_capability_verified", False),
        ("risk", "single_execution_owner", False),
        ("risk", "one_time_user_armed", False),
        ("risk", "hard_stop_active", True),
        ("provenance", "backtest_status", "NOT_VALIDATED"),
        ("mode", None, "RESEARCH"),
    ]:
        broken = copy.deepcopy(candidate)
        if field is None:
            broken[path] = value
        else:
            broken[path][field] = value
        assert not _valid(broken), (path, field)
    broken = copy.deepcopy(candidate)
    broken["risk"]["blockers"] = ["RECONCILIATION_PENDING"]
    assert not _valid(broken)


def test_flat_cannot_permit_execution():
    candidate = _ready()
    candidate["signal"].update(side="FLAT", quantity=0)
    assert not _valid(candidate)


def test_documented_no_trade_sample_matches_schema():
    sample_path = SCHEMA_FILE.with_name("decision.example.NO_TRADE.json")
    sample = json.loads(sample_path.read_text(encoding="utf-8"))
    assert _valid(sample)
    assert sample["signal"]["side"] == "FLAT"
    assert sample["execution_permitted"] is False
    assert sample["risk"]["hard_stop_active"] is True
