"""Synthetic self-contained contract tests; never access broker or live account."""
import copy
from datetime import datetime, timezone
import json
import pytest
from jsonschema import Draft202012Validator

from services.trading.bplus.w3.pg_handoff import build_handoff, SCHEMA
from services.trading.bplus.validation import content_hash
from services.trading.bplus.w2.replay import EXPECTED_CORE, EXPECTED_FORECAST


def evidence():
    state = {"hash": "1" * 64, "table_rows": {"paper_events": 2325, "paper_orders": 0}}
    replay = {
        'core_result_hash': EXPECTED_CORE,
        'forecast_trajectory_hash': EXPECTED_FORECAST,
        "source": {"source_data_hash": "2" * 64},
        "actual_archive_rows_processed": 2325,
        "no_trade_decisions": 2325,
        "saved_model_forecasts": 27900,
        "strategy_candidates_evaluated": 11625,
        "fake_order_intents": 0, "fake_fills": 0,
        "execution_permitted": False,
    }
    r = {
        "version": "w3.actual.replay.v1",
        "status": "PASS_FINITE_REPLAY_NOT_G_INT3_APPROVAL",
        "complete_replay": True, "execution_permitted": False,
        "approved_models": 0, "real_forward_rows": 0,
        "replay": replay, "audit_tail_hash": "3" * 64,
        "pre_backup_state": state, "restored_state": state,
    }
    r["report_hash"] = content_hash(r)
    a = {
        "tail_hash": "3" * 64, "unclosed_transactions": [],
        "main_size_decreases": [], "successful_events": 2325,
        "verified_checkpoints": 24, "records": 307041,
    }
    return r, a, state


def build():
    report, audit, state = evidence()
    return build_handoff(
        report, audit, state, state, state,
        repo_commit="4" * 40, recorded_at_utc="2026-10-17T08:00:00+00:00"
    )


def test_handoff_passes_existing_portable_schema_and_never_approves():
    r = build()
    Draft202012Validator(json.loads(SCHEMA.read_text())).validate(r["decision"])
    assert r["decision"]["signal"]["side"] == "FLAT"
    assert r["decision"]["signal"]["quantity"] == 0
    assert r["decision"]["market_data"]["freshness_verified"] is False
    assert not r["decision"]["strategy"]["approved_revision"]
    assert not r["execution_permitted"]
    assert r["external_orders"] == 0 and r["account_requests"] == 0
    assert r["handoff_hash"] == content_hash({k: v for k, v in r.items() if k != "handoff_hash"})


@pytest.mark.parametrize("field,value", [
    ("approved_models", 1),
    ("real_forward_rows", 2325),
    ("execution_permitted", True),
    ("complete_replay", False),
    ("status", "PASS"),
])
def test_ineligible_report_is_rejected_even_with_recomputed_hash(field, value):
    report, audit, state = evidence()
    report[field] = value
    report["report_hash"] = content_hash({k:v for k,v in report.items() if k != "report_hash"})
    with pytest.raises(ValueError, match="W3_HANDOFF"):
        build_handoff(report, audit, state, state, state,
                      repo_commit="4"*40, recorded_at_utc="2026-10-17T08:00:00Z")


def test_fake_orders_audit_tamper_and_old_snapshot_all_rejected():
    report, audit, state = evidence()
    report["replay"]["fake_fills"] = 1
    report["report_hash"] = content_hash({k:v for k,v in report.items() if k != "report_hash"})
    with pytest.raises(ValueError, match="NO_TRADE"):
        build_handoff(report, audit, state, state, state,
                      repo_commit="4"*40, recorded_at_utc="2026-10-17T08:00:00Z")
    report, audit, state = evidence()
    audit["unclosed_transactions"] = ["unexpected"]
    with pytest.raises(ValueError, match="AUDIT"):
        build_handoff(report, audit, state, state, state,
                      repo_commit="4"*40, recorded_at_utc="2026-10-17T08:00:00Z")
    report, audit, state = evidence()
    with pytest.raises(ValueError, match="LOGICAL"):
        build_handoff(report, audit, state, {"hash": "9"*64}, state,
                      repo_commit="4"*40, recorded_at_utc="2026-10-17T08:00:00Z")


def test_bad_commit_and_non_utc_clock_rejected():
    report, audit, state = evidence()
    with pytest.raises(ValueError, match="PINNED"):
        build_handoff(report, audit, state, state, state,
                      repo_commit="not-a-commit", recorded_at_utc="2026-10-17T08:00:00Z")
    with pytest.raises(ValueError, match="UTC_TIMESTAMP"):
        build_handoff(report, audit, state, state, state,
                      repo_commit="4"*40, recorded_at_utc="2026-10-17T17:00:00+09:00")


@pytest.mark.parametrize('key', ['core_result_hash', 'forecast_trajectory_hash'])
def test_recomputed_report_hash_cannot_replace_frozen_trajectory(key):
    report, audit, state = evidence()
    report['replay'][key] = '0'*64
    report['report_hash'] = content_hash({k:v for k,v in report.items() if k!='report_hash'})
    with pytest.raises(ValueError, match='FROZEN_CORE_FORECAST'):
        build_handoff(report, audit, state, state, state,
                      repo_commit='4'*40, recorded_at_utc='2026-10-17T08:00:00Z')

