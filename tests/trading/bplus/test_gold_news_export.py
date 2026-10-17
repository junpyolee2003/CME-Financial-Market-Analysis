"""Gold export tests use only synthetic NewsEvents; never live/DEMO feeds."""
import hashlib
import json
import pytest

from scripts.export_gold_news_to_bridge import convert_events, export
from services.trading.bplus.news_bridge.gold import GoldArchive, normalize


def synthetic_event():
    text = "SYNTHETIC TEST: CPI rises, no real news item."
    return {"id": "qa-event", "items": [{
        "id": "WalterBloomberg-123456", "sourceId": "WalterBloomberg",
        "externalId": "123456", "sourceUrl": "https://t.me/WalterBloomberg/123456",
        "headline": "SYNTHETIC TEST: CPI rises", "body": text,
        "publishedAt": "2026-10-15T12:00:00Z",
        "receivedAt": "2026-10-15T12:00:01Z",
        "classifiedAt": "2026-10-15T12:00:02Z",
        "storedAt": "2026-10-15T12:00:03Z", "pushedAt": None,
        "assets": ["NASDAQ"], "categories": ["INFLATION"],
        "countries": ["US"], "direction": [{
            "asset": "NASDAQ", "direction": "bearish",
            "confidence": "medium", "basis": "price"
        }],
        "eventType": "INFLATION", "duplicateGroupId": "qa-event",
        "importanceScore": 78, "confidence": 55,
        "sourceReliability": 90,
    }]}


def test_gold_json_events_convert_to_existing_bridge_without_raw_body():
    event = synthetic_event()
    rows = convert_events({"events": [event]}, exported_at_utc="2026-10-17T00:00:00Z")
    assert len(rows) == 1
    r = rows[0]
    assert r["bodyHash"] == hashlib.sha256(event["items"][0]["body"].encode()).hexdigest()
    assert "body" not in r and "SYNTHETIC TEST: CPI rises, no real news" not in json.dumps(r)
    assert r["receivedAt"].startswith("2026-10-15T12:00:01")
    assert r["originMode"] == "UNKNOWN"
    assert r["revisionHistory"] == "UNKNOWN_REVISION_HISTORY"
    assert r["telegramVerified"] is None
    assert normalize(r)["available_at"] is not None
    a = GoldArchive(rows)
    assert a.status()["live_connected"] is False
    assert len(a.rows) == 1


def test_read_only_export_writes_jsonl_new_file_and_does_not_rewrite_source(tmp_path):
    original = {"events": [synthetic_event()]}
    input_path = tmp_path / "authorized.json"
    input_path.write_text(json.dumps(original), encoding="utf-8")
    before = input_path.read_bytes()
    target = tmp_path / "gold.jsonl"
    receipt = export(input_path, target, exported_at_utc="2026-10-17T00:00:00Z")
    assert input_path.read_bytes() == before
    assert receipt["exported_record_count"] == 1
    assert receipt["external_requests"] == 0 and not receipt["live_collector_verified"]
    assert not receipt["execution_permitted"]
    assert receipt["output_jsonl_sha256"] == hashlib.sha256(target.read_bytes()).hexdigest()
    assert len(GoldArchive([json.loads(s) for s in target.read_text().splitlines()]).rows) == 1
    with pytest.raises(FileExistsError, match="OVERWRITE"):
        export(input_path, target)


@pytest.mark.parametrize("patch,reason", [
    ({"body": None}, "BODY_REQUIRED"),
    ({"receivedAt": None}, "RECEIPT_REQUIRED"),
    ({"externalId": "demo-5"}, "SOURCE_ID_MISMATCH"),
    ({"sourceId": "UnknownSender"}, "SOURCE_ID_MISMATCH"),
    ({"duplicateGroupId": "wrong"}, "GROUP_CONFLICT"),
    ({"sourceUrl": "https://fake.com/"}, "MESSAGE_URL_MISMATCH"),
    ({"classifiedAt": None}, "CLASSIFICATION"),
])
def test_invalid_or_mock_item_not_converted(patch, reason):
    e = synthetic_event()
    e["items"][0].update(patch)
    with pytest.raises(ValueError, match=reason):
        convert_events([e], exported_at_utc="2026-10-17T00:00:00Z")


def test_same_message_different_body_is_conflict():
    e = synthetic_event()
    other = json.loads(json.dumps(e))
    other["items"][0]["body"] = "SYNTHETIC: later edit with unproven revision"
    with pytest.raises(ValueError, match="DUPLICATE_NEWS_ID_CONFLICT"):
        convert_events([e, other], exported_at_utc="2026-10-17T00:00:00Z")


def test_api_response_with_missing_items_rejected():
    with pytest.raises(ValueError, match="NEWS_EVENT_SCHEMA_REQUIRED"):
        convert_events({"events": [{"id": "qa-event"}]},
                       exported_at_utc="2026-10-17T00:00:00Z")
