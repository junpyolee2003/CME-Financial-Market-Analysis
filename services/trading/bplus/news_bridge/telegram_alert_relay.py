"""Offline, metadata-only parsing of a user's *own* Telegram Desktop chat export.

This is an alert RELAY research receipt, never a Gold NewsItem, Gold server
first-receipt or a PIT/trading feature. No Telegram login, network or orders.
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import re

MAX_INPUT_BYTES = 64 * 1024 * 1024
MAX_MESSAGES = 20000
MAX_TEXT_LENGTH = 16000
LINK = re.compile(r"https://t\.me/(WalterBloomberg|FinancialJuice)/([1-9][0-9]*)")
FIRST_SCORE = re.compile(r"^\s*[^\r\n]*?\b([0-9]{1,3})/100\s*$")
CONFIDENCE = re.compile(r"^Confidence\s+([0-9]{1,3})/100\b", re.MULTILINE | re.IGNORECASE)


def _utc(value: str) -> datetime:
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("AWARE_UTC_EXPORT_TIME_REQUIRED")
    return result.astimezone(timezone.utc)


def _text(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
            else:
                raise ValueError("UNEXPECTED_TELEGRAM_TEXT_SPAN")
        return "".join(parts)
    raise ValueError("TELEGRAM_TEXT_REQUIRED")


def parse_desktop_export(payload: object, *, expected_chat: str, exported_at_utc: str):
    """Return only de-identified alert metadata, never text/chat/user metadata."""
    if not isinstance(expected_chat, str) or not expected_chat.strip():
        raise ValueError("EXPLICIT_CHAT_SELECTION_REQUIRED")
    if not isinstance(payload, dict) or payload.get("name") != expected_chat:
        raise ValueError("TELEGRAM_CHAT_NAME_MISMATCH")
    messages = payload.get("messages")
    if not isinstance(messages, list) or len(messages) > MAX_MESSAGES:
        raise ValueError("BOUNDED_TELEGRAM_DESKTOP_MESSAGES_REQUIRED")
    exported = _utc(exported_at_utc)
    seen = {}
    output = []
    skipped = 0
    duplicate_count = 0
    for row in messages:
        if not isinstance(row, dict):
            raise ValueError("TELEGRAM_MESSAGE_OBJECT_REQUIRED")
        if row.get("type") != "message" or not row.get("text"):
            skipped += 1
            continue
        value = _text(row["text"])
        if len(value) > MAX_TEXT_LENGTH:
            raise ValueError("TELEGRAM_ALERT_TEXT_TOO_LONG")
        lines = value.splitlines()
        importance = FIRST_SCORE.fullmatch(lines[0]) if lines else None
        confidence = CONFIDENCE.search(value)
        links = sorted(set(f"https://t.me/{m.group(1)}/{m.group(2)}" for m in LINK.finditer(value)))
        if not importance or not confidence or not links:
            skipped += 1
            continue
        score, conf = int(importance.group(1)), int(confidence.group(1))
        if score > 100 or conf > 100:
            raise ValueError("TELEGRAM_ALERT_SCORE_INVALID")
        stamp = row.get("date_unixtime")
        if not isinstance(stamp, (str, int)) or not re.fullmatch(r"[0-9]{10,11}", str(stamp)):
            raise ValueError("TELEGRAM_PLATFORM_TIMESTAMP_REQUIRED")
        posted = datetime.fromtimestamp(int(stamp), timezone.utc)
        if posted > exported + timedelta(minutes=5):
            raise ValueError("TELEGRAM_PLATFORM_TIME_AFTER_EXPORT")
        message_id = row.get("id")
        if type(message_id) is not int or message_id < 1:
            raise ValueError("TELEGRAM_MESSAGE_ID_REQUIRED")
        identity = str(message_id)
        text_hash = hashlib.sha256(value.encode("utf-8")).hexdigest()
        if identity in seen:
            if seen[identity] != text_hash:
                raise ValueError("TELEGRAM_DUPLICATE_MESSAGE_ID_CONFLICT")
            duplicate_count += 1
            continue
        seen[identity] = text_hash
        output.append({
            "version": "cme.telegram.gold-alert-relay.research.v1",
            "role": "TELEGRAM_DELIVERED_ALERT_ONLY_NOT_GOLD_NEWSITEM",
            "platform_message_sha256": hashlib.sha256(identity.encode("ascii")).hexdigest(),
            "alert_text_sha256": text_hash,
            "alert_posted_at_utc": posted.isoformat(),
            "local_imported_at_utc": exported.isoformat(),
            "research_available_at_utc": exported.isoformat(),
            "source_urls": links,
            "importance_score": score,
            "confidence_score": conf,
            "gold_first_receipt_attested": False,
            "news_revision_history_attested": False,
            "source_article_original_text_available": False,
            "news_pit_verified": False,
            "execution_permitted": False,
        })
    output.sort(key=lambda r: (r["alert_posted_at_utc"], r["platform_message_sha256"]))
    return output, {"input_messages": len(messages), "skipped_not_matching_gold_alert": skipped,
                    "matching_alerts": len(output), "duplicate_count": duplicate_count}


def _exclusive(path: Path, blob: bytes):
    if path.exists() or path.is_symlink():
        raise FileExistsError("REFUSE_TO_OVERWRITE_TELEGRAM_EVIDENCE")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(blob)
        stream.flush()
        os.fsync(stream.fileno())


def export_file(src: Path, dest: Path, receipt: Path, *, expected_chat: str, exported_at_utc: str | None = None):
    src, dest, receipt = Path(src), Path(dest), Path(receipt)
    if not src.is_file() or src.is_symlink() or src.stat().st_size > MAX_INPUT_BYTES:
        raise ValueError("BOUNDED_LOCAL_TELEGRAM_EXPORT_REQUIRED")
    if dest == receipt or src in (dest, receipt):
        raise ValueError("DISTINCT_NEW_OUTPUTS_REQUIRED")
    if any(p.exists() or p.is_symlink() for p in (dest, receipt)):
        raise FileExistsError("REFUSE_TO_OVERWRITE_TELEGRAM_EVIDENCE")
    raw = src.read_bytes()
    payload = json.loads(raw.decode("utf-8-sig"))
    exported_at_utc = exported_at_utc or datetime.now(timezone.utc).isoformat()
    rows, summary = parse_desktop_export(payload, expected_chat=expected_chat, exported_at_utc=exported_at_utc)
    encoded = ("".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in rows)).encode("utf-8")
    audit = {
        "version": "cme.telegram.gold-alert-relay.offline.receipt.v1",
        "status": "ALERT_RELAY_RESEARCH_ONLY_NOT_GOLD_SOURCE_PROOF",
        "input_sha256": hashlib.sha256(raw).hexdigest(),
        "sanitized_output_sha256": hashlib.sha256(encoded).hexdigest(),
        "checked_at_utc": _utc(exported_at_utc).isoformat(),
        **summary,
        "actual_gold_newsitem_rows": 0,
        "actual_gold_news_reaction_rows": 0,
        "gold_live_collector_connected": False,
        "news_pit_verified": False,
        "alert_post_date_is_not_gold_first_receipt": True,
        "execution_permitted": False,
        "account_requests": 0,
        "external_requests": 0,
        "external_orders": 0,
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    receipt.parent.mkdir(parents=True, exist_ok=True)
    _exclusive(dest, encoded)
    _exclusive(receipt, (json.dumps(audit, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    return audit
