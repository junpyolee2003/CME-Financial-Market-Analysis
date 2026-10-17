"""Synthetic S3 Gold->B+ negative integration. No real/news/order network."""
import hashlib
import json
import pytest

from scripts.audit_gold_news_bridge import audit_gold_jsonl
from services.trading.bplus.validation import content_hash


def record(*, published="2026-10-17T09:00:00Z", received="2026-10-17T09:00:02Z",
           classified="2026-10-17T09:00:03Z", body="a", source_id="WalterBloomberg",
           external_id="301", group="test-news-1", **extra):
    return {
        "exportVersion": "gold.NewsItem.v1",
        "upstreamCommit": "63db5c540d0aab64505fc61ce447ce2143c4380a",
        "sourceId": source_id, "externalId": external_id,
        "sourceUrl": f"https://t.me/{source_id}/{external_id}",
        "bodyHash": hashlib.sha256(body.encode()).hexdigest(),
        "headline": "Synthetic CPI unexpectedly rises",
        "publishedAt": published, "receivedAt": received,
        "classifiedAt": classified, "storedAt": "2026-10-17T09:00:04Z",
        "pushedAt": None, "importanceScore": 80, "confidence": 50,
        "sourceReliability": 90, "assets": ["NASDAQ"],
        "categories": ["INFLATION"], "countries": ["US"],
        "direction": [{"asset": "NASDAQ", "direction": "bearish", "confidence": "medium", "basis": "price"}],
        "eventType": "INFLATION", "duplicateGroupId": group,
        "telegramVerified": True, "originMode": "UNKNOWN",
        "revisionHistory": "UNKNOWN_REVISION_HISTORY",
        "exportedAt": "2026-10-17T11:00:00Z",
        **extra,
    }


def dump(tmp_path, *rows):
    path = tmp_path / "gold.jsonl"
    path.write_text("".join(json.dumps(r, sort_keys=True)+"\n" for r in rows), encoding="utf-8")
    return path


def test_sql_shaped_item_can_reach_s3_but_never_trade(tmp_path):
    path = dump(tmp_path, record())
    a = audit_gold_jsonl(path, "2026-10-17T09:00:10Z")
    assert a["input_rows"] == 1 and a["accepted_rows"] == 1
    assert a["verified_telegram_flags_in_export"] == 1
    assert a["rows_without_complete_acquisition_revision_proof"] == 1
    assert a["research_status"] == "RETROSPECTIVE_UNVERIFIED_ONLY"
    assert a["retrospective_features"] > 0
    assert not a["gold_bridge_live_connected"] and not a["news_pit_verified"]
    assert "NEWS_INVALID_OR_STALE" in a["shadow_input_gate"]["blockers"]
    assert a["shadow_input_gate"]["strategy"] == "NO_TRADE"
    assert a["shadow_input_gate"]["quantity"] == 0
    assert a["external_orders"] == a["approved_models"] == 0
    assert a["receipt_hash"] == content_hash({k:v for k,v in a.items() if k != "receipt_hash"})


def test_after_publication_before_classification_no_news_is_known(tmp_path):
    path = dump(tmp_path, record())
    a = audit_gold_jsonl(path, "2026-10-17T09:00:02Z")
    assert a["asof_candidate_rows"] == 0
    assert a["retrospective_features"] == 0
    assert "NEWS_UNAVAILABLE" in a["shadow_input_gate"]["blockers"]


def test_future_backfill_cannot_become_historical_asof(tmp_path):
    row = record(received="2026-10-19T11:00:00Z", classified="2026-10-19T11:00:01Z")
    path = dump(tmp_path, row)
    a = audit_gold_jsonl(path, "2026-10-17T09:00:10Z")
    assert a["retrospective_features"] == 0
    assert not a["live_first_receipt_attested"]


def test_invalid_id_quarantined_and_gate_remains_no_trade(tmp_path):
    path = dump(tmp_path, record(external_id="demo_fake"))
    a = audit_gold_jsonl(path, "2026-10-17T09:00:10Z")
    assert a["rejected_rows"] == 1
    assert a["research_status"] == "QUARANTINED_EXPORT"
    assert a["retrospective_features"] == 0
    assert a["shadow_input_gate"]["execution_permitted"] is False


def test_same_revision_replaced_body_quarantines_conflict(tmp_path):
    a1 = record(body="first")
    a2 = record(body="changed")
    path = dump(tmp_path, a1, a2)
    result = audit_gold_jsonl(path, "2026-10-17T09:00:10Z")
    assert result["research_status"] == "QUARANTINED_EXPORT"
    assert result["rejection_reasons"]["UNKNOWN_EDIT_HISTORY_CONFLICT"] == 1
    assert not result["execution_permitted"]


def test_empty_file_is_explicitly_blocked(tmp_path):
    path = dump(tmp_path)
    a = audit_gold_jsonl(path, "2026-10-17T09:00:10Z")
    assert a["input_rows"] == 0 and a["research_status"] == "BLOCKED_NO_REAL_NEWS_INPUT"
    assert a["retrospective_features"] == 0
    assert "NEWS_UNAVAILABLE" in a["shadow_input_gate"]["blockers"]


def test_untrusted_secret_field_is_not_echoed(tmp_path):
    path = dump(tmp_path, record(api_key="PRIVATE_NEVER_REPORT_THIS"))
    a = audit_gold_jsonl(path, "2026-10-17T09:00:10Z")
    assert a["rejected_rows"] == 1
    assert "PRIVATE_NEVER_REPORT_THIS" not in json.dumps(a)


def test_corrupt_json_never_becomes_empty_good_export(tmp_path):
    path = tmp_path / "corrupt.jsonl"
    path.write_text('{"sourceId":"WalterBloomberg"\n')
    with pytest.raises(ValueError, match="S3_INVALID_JSONL"):
        audit_gold_jsonl(path, "2026-10-17T09:00:10Z")


def test_sql_export_has_readonly_transaction_and_no_historical_pit_promotion():
    from pathlib import Path
    sql = (Path(__file__).resolve().parents[3]/"scripts/export_gold_news_readonly.sql").read_text()
    assert sql.splitlines()[0] == chr(92) + "set ON_ERROR_STOP on"
    assert "BEGIN TRANSACTION READ ONLY" in sql
    assert 'WHERE i."telegramVerified" IS TRUE' in sql
    assert "'originMode','UNKNOWN'" in sql
    assert "'revisionHistory','UNKNOWN_REVISION_HISTORY'" in sql
    assert "ROLLBACK" in sql


def test_mixed_valid_and_invalid_batch_never_emits_research_features(tmp_path):
    path = dump(tmp_path, record(external_id="301"), record(external_id="bad-id"))
    receipt = audit_gold_jsonl(path, "2026-10-17T09:00:10Z")
    assert receipt["accepted_rows"] == 1
    assert receipt["rejected_rows"] == 1
    assert receipt["retrospective_features"] == 0
    assert receipt["event_groups"] == 0
    assert receipt["research_status"] == "QUARANTINED_EXPORT"
    assert receipt["shadow_input_gate"]["strategy"] == "NO_TRADE"
    assert receipt["shadow_input_gate"]["execution_permitted"] is False


def test_conflicting_body_batch_has_no_research_features(tmp_path):
    path = dump(tmp_path, record(body="original"), record(body="tampered"))
    receipt = audit_gold_jsonl(path, "2026-10-17T09:00:10Z")
    assert receipt["rejection_reasons"]["UNKNOWN_EDIT_HISTORY_CONFLICT"] == 1
    assert receipt["retrospective_features"] == 0
    assert receipt["event_groups"] == 0
    assert receipt["execution_permitted"] is False


@pytest.mark.parametrize("patch", [
    {"receivedAt": "2026-10-17T08:59:59Z"},
    {"classifiedAt": "2026-10-17T09:00:01Z"},
    {"storedAt": "2026-10-17T09:00:02Z"},
    {"pushedAt": "2026-10-17T09:00:03Z", "storedAt": "2026-10-17T09:00:04Z"},
])
def test_news_clock_reversal_is_quarantined(tmp_path, patch):
    path = dump(tmp_path, record(**patch))
    receipt = audit_gold_jsonl(path, "2026-10-17T09:00:10Z")
    assert receipt["rejection_reasons"]["NEWS_CLOCK_ORDER_INVALID"] == 1
    assert receipt["retrospective_features"] == 0
    assert receipt["shadow_input_gate"]["execution_permitted"] is False
