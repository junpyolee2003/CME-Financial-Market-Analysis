"""Synthetic Telegram Desktop chat-export fixtures only; never Telegram network."""
from datetime import datetime, timezone
import hashlib
import json
import pytest

from services.trading.bplus.news_bridge.telegram_alert_relay import parse_desktop_export, export_file


def fake_chat():
    return {
        "name":"SYNTHETIC Gold Bot Alerts","type":"personal_chat",
        "messages":[
            {"id":5,"type":"message","date_unixtime":"1792314000",
             "text":["🟡 · 80/100\nSYNTHETIC CPI market headline\nNASDAQ\nConfidence 67/100 · 1 sources reporting\n",
                     {"type":"link","text":"WalterBloomberg: https://t.me/WalterBloomberg/305"}]},
            {"id":6,"type":"service","date_unixtime":"1792314000","text":"some personal metadata"}
        ]
    }

NOW="2026-10-19T12:00:00+00:00"


def test_research_only_alerts_never_become_gold_newsitem_or_pit():
    rows,s=parse_desktop_export(fake_chat(),expected_chat="SYNTHETIC Gold Bot Alerts",exported_at_utc=NOW)
    assert s["matching_alerts"]==1 and s["input_messages"]==2
    assert rows[0]["source_urls"]==["https://t.me/WalterBloomberg/305"]
    assert rows[0]["importance_score"]==80 and rows[0]["confidence_score"]==67
    assert rows[0]["research_available_at_utc"]==NOW
    assert rows[0]["gold_first_receipt_attested"] is False
    assert rows[0]["execution_permitted"] is False
    assert rows[0]["role"]=="TELEGRAM_DELIVERED_ALERT_ONLY_NOT_GOLD_NEWSITEM"
    assert "SYNTHETIC CPI" not in json.dumps(rows)
    assert "SYNTHETIC Gold Bot Alerts" not in json.dumps(rows)
    assert "body" not in rows[0]


def test_new_local_metadata_file_and_receipt_do_not_modify_source(tmp_path):
    path=tmp_path/"result.json"
    path.write_text(json.dumps(fake_chat()),encoding="utf8")
    original=path.read_bytes()
    out=tmp_path/"redacted.jsonl";receipt=tmp_path/"receipt.json"
    result=export_file(path,out,receipt,expected_chat="SYNTHETIC Gold Bot Alerts",exported_at_utc=NOW)
    assert original==path.read_bytes()
    assert result["actual_gold_newsitem_rows"]==0
    assert hashlib.sha256(out.read_bytes()).hexdigest()==result["sanitized_output_sha256"]
    assert receipt.is_file() and result["matching_alerts"]==1
    with pytest.raises(FileExistsError):
        export_file(path,out,receipt,expected_chat="SYNTHETIC Gold Bot Alerts",exported_at_utc=NOW)


@pytest.mark.parametrize("mutator",[
    lambda p:p.update(name="Unrelated private chat"),
    lambda p:p["messages"][0].update(id=0),
    lambda p:p["messages"][0].update(date_unixtime=None),
    lambda p:p["messages"][0].update(date_unixtime="99999999999"),
    lambda p:p["messages"].append({"id":5,"type":"message","date_unixtime":"1792314000",
          "text":"🟡 · 81/100\nchanged\nConfidence 70/100\nhttps://t.me/WalterBloomberg/305"}),
])
def test_wrong_chat_unproven_clock_or_conflicting_id_is_rejected(mutator):
    p=fake_chat();mutator(p)
    with pytest.raises(ValueError):
        parse_desktop_export(p,expected_chat="SYNTHETIC Gold Bot Alerts",exported_at_utc=NOW)


def test_non_gold_messages_do_not_become_gold_alerts():
    p=fake_chat();p["messages"][0]["text"]="private message without alert format"
    rows,receipt=parse_desktop_export(p,expected_chat="SYNTHETIC Gold Bot Alerts",exported_at_utc=NOW)
    assert rows==[] and receipt["matching_alerts"]==0


def test_alert_posted_time_never_used_as_research_available_time():
    r,_=parse_desktop_export(fake_chat(),expected_chat="SYNTHETIC Gold Bot Alerts",exported_at_utc=NOW)
    assert datetime.fromisoformat(r[0]["research_available_at_utc"]) > datetime.fromisoformat(r[0]["alert_posted_at_utc"])


def test_duplicate_platform_delivery_counts_only_identical_repeats():
    p=fake_chat();p["messages"].insert(1,dict(p["messages"][0]))
    rows,summary=parse_desktop_export(p,expected_chat="SYNTHETIC Gold Bot Alerts",exported_at_utc=NOW)
    assert len(rows)==1 and summary["duplicate_count"]==1


def test_source_script_declares_direct_cli_repository_bootstrap():
    from pathlib import Path
    cli=Path(__file__).resolve().parents[3]/"scripts/work4_telegram_alert_export.py"
    assert "sys.path.insert(0" in cli.read_text()
