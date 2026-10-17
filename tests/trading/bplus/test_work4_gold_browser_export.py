"""Local synthetic QA of browser export's strict JSONL downstream contract."""
import hashlib
import json
from pathlib import Path

import pytest

from scripts.audit_gold_news_bridge import audit_gold_jsonl
from services.trading.bplus.news_bridge.gold import GoldArchive

JS = Path(__file__).resolve().parents[3] / "scripts" / "work4_gold_local_browser_export.js"


def browser_shaped_record():
    return {
        "exportVersion": "gold.NewsItem.v1",
        "upstreamCommit": "63db5c540d0aab64505fc61ce447ce2143c4380a",
        "id": "WalterBloomberg-310321", "sourceId": "WalterBloomberg",
        "externalId": "310321", "sourceUrl": "https://t.me/WalterBloomberg/310321",
        "headline": "SYNTHETIC QA only", "bodyHash": hashlib.sha256(b"Synthetic news text").hexdigest(),
        "publishedAt": "2026-10-17T09:00:00Z",
        "receivedAt": "2026-10-17T09:00:02Z",
        "classifiedAt": "2026-10-17T09:00:03Z",
        "storedAt": None, "pushedAt": None,
        "importanceScore": 80, "confidence": 53, "sourceReliability": 90,
        "assets": ["NASDAQ"], "categories": ["INFLATION"], "countries": ["US"],
        "direction": [{"asset": "NASDAQ", "direction": "bearish", "confidence": "medium", "basis": "CPI"}],
        "eventType": "INFLATION", "duplicateGroupId": "fake-event",
        "telegramVerified": None, "originMode": "UNKNOWN", "revision": 0,
        "revisionHistory": "UNKNOWN_REVISION_HISTORY",
        "exportedAt": "2026-10-17T09:30:00Z",
    }


def test_browser_export_static_safety_contract():
    source = JS.read_text(encoding="utf-8")
    assert 'new URL("/api/events?minimum=0", location.origin)' in source
    assert 'credentials: "same-origin"' in source
    assert "const sourceNames" in source
    assert 'bodyHash:await sha256(x.body)' in source
    assert 'originMode:"UNKNOWN"' in source
    assert 'revisionHistory:"UNKNOWN_REVISION_HISTORY"' in source
    assert "whole_history_verified:false" in source
    assert "first_live_receipt_verified:false" in source
    assert "account_requests:0" in source
    assert "external_orders:0" in source
    assert "fetch(" in source
    assert "method: \"GET\"" in source
    assert "fetch(endpoint.toString()" in source
    assert "GOLD_MOCK_NEWS_MUST_NOT_BE_EXPORTED_AS_REAL" in source
    assert "/api/health/telegram" in source
    assert "/sendMessage" not in source
    assert "TELEGRAM_ALERT_BOT_TOKEN" not in source
    assert "window.localStorage" not in source


def test_gold_browser_metadata_can_enter_existing_s3_audit_no_trade(tmp_path):
    record = browser_shaped_record()
    path = tmp_path / "news.jsonl"
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    archive = GoldArchive([record])
    assert archive.status()["input_rows"] == 1
    assert archive.status()["live_connected"] is False
    result = audit_gold_jsonl(path, "2026-10-17T09:05:00Z")
    assert result["input_rows"] == 1
    assert result["rejected_rows"] == 0
    assert result["retrospective_features"] > 0
    assert result["news_pit_verified"] is False
    assert result["gold_bridge_live_connected"] is False
    assert result["shadow_input_gate"]["strategy"] == "NO_TRADE"
    assert result["execution_permitted"] is False


def test_missing_classification_rejected_as_live_feature(tmp_path):
    r = browser_shaped_record()
    r["classifiedAt"] = None
    path = tmp_path / "news.jsonl"
    path.write_text(json.dumps(r) + "\n", encoding="utf-8")
    result = audit_gold_jsonl(path, "2026-10-17T09:05:00Z")
    assert result["retrospective_features"] == 0
    assert result["news_pit_verified"] is False


def test_source_message_identity_violation_quarantines_entire_batch(tmp_path):
    r = browser_shaped_record()
    r["sourceUrl"] = "https://example.invalid/false-news"
    path = tmp_path / "news.jsonl"
    path.write_text(json.dumps(r) + "\n", encoding="utf-8")
    result = audit_gold_jsonl(path, "2026-10-17T09:05:00Z")
    assert result["rejected_rows"] == 1
    assert result["retrospective_features"] == 0
    assert not result["execution_permitted"]
