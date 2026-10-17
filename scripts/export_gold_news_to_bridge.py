"""Local, read-only conversion of an *authorized* Gold NewsEvent JSON export.

Input: already-exported Gold /api/events response or a list of NewsEvent
objects from an authorized read-only PostgreSQL/PGlite snapshot.
Output: line-delimited metadata for CME GoldArchive (NO news body or secrets).
No network, source account, Telegram, database access, credentials, trading
orders or collection can be performed by this tool. Export != live evidence.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path

from services.trading.bplus.news_bridge.gold import normalize, UPSTREAM


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def convert_events(payload, *, exported_at_utc):
    if isinstance(payload, dict) and set(payload) == {"events"}:
        events = payload["events"]
    elif isinstance(payload, list):
        events = payload
    else:
        raise ValueError("GOLD_AUTHORIZED_NEWS_EVENTS_JSON_REQUIRED")
    if not isinstance(events, list) or len(events) > 200000:
        raise ValueError("GOLD_BOUNDED_EVENT_LIST_REQUIRED")
    rows = []
    seen = {}
    for event in events:
        if not isinstance(event, dict) or not isinstance(event.get("id"), str) or not isinstance(event.get("items"), list):
            raise ValueError("GOLD_NEWS_EVENT_SCHEMA_REQUIRED")
        for item in event["items"]:
            if not isinstance(item, dict):
                raise ValueError("GOLD_NEWS_ITEM_SCHEMA_REQUIRED")
            source = item.get("sourceId")
            external_id = item.get("externalId")
            body = item.get("body")
            if not isinstance(body, str) or not body.strip():
                raise ValueError("GOLD_NEWS_BODY_REQUIRED_FOR_HASH")
            if item.get("id") != f"{source}-{external_id}":
                raise ValueError("GOLD_NEWS_ITEM_SOURCE_ID_MISMATCH")
            if item.get("duplicateGroupId") != event["id"]:
                raise ValueError("GOLD_NEWS_EVENT_GROUP_CONFLICT")
            if not all(isinstance(item.get(k), str) and item[k] for k in
                       ("publishedAt", "receivedAt", "headline", "sourceUrl")):
                raise ValueError("GOLD_NEWS_ORIGINAL_RECEIPT_REQUIRED")
            out = {
                "exportVersion": "gold.newsitem.export.v1",
                "id": item["id"], "sourceId": source,
                "externalId": str(external_id), "sourceUrl": item["sourceUrl"],
                "bodyHash": _digest(body.encode("utf-8")), "headline": item["headline"],
                "publishedAt": item["publishedAt"], "receivedAt": item["receivedAt"],
                "classifiedAt": item.get("classifiedAt"), "storedAt": item.get("storedAt"),
                "pushedAt": item.get("pushedAt"),
                "importanceScore": item.get("importanceScore"),
                "confidence": item.get("confidence"),
                "sourceReliability": item.get("sourceReliability"),
                "assets": item.get("assets"), "categories": item.get("categories"),
                "countries": item.get("countries", []), "direction": item.get("direction"),
                "eventType": item.get("eventType"),
                "duplicateGroupId": item["duplicateGroupId"],
                # Gold schema does not establish first-live-collection or edit history.
                "telegramVerified": item.get("telegramVerified"),
                "originMode": "UNKNOWN", "revision": 0,
                "revisionHistory": "UNKNOWN_REVISION_HISTORY",
                "exportedAt": exported_at_utc, "upstreamCommit": UPSTREAM,
            }
            # Reuse CME's existing Gold schema and strict source/time validation.
            out = normalize(out)
            if out.get("receivedAt") is None or out.get("available_at") is None:
                raise ValueError("GOLD_UNVERIFIABLE_NEWS_RECEIPT_OR_CLASSIFICATION")
            if out["sourceId"] not in ("WalterBloomberg", "FinancialJuice"):
                raise ValueError("GOLD_UNSUPPORTED_SOURCE")
            # No generated analysis fields are needed in the raw export.
            allowed = frozenset(out) - {"available_at", "mappedAssets", "record_hash"}
            out = {k: out[k] for k in sorted(allowed)}
            key = (source, str(external_id))
            if key in seen:
                if seen[key] != out:
                    raise ValueError("GOLD_DUPLICATE_NEWS_ID_CONFLICT")
                continue
            seen[key] = out
            rows.append(out)
    rows.sort(key=lambda r: (r["receivedAt"], r["sourceId"], r["externalId"]))
    return rows


def export(input_path, output_path, *, exported_at_utc=None):
    src, out = Path(input_path), Path(output_path)
    if not src.is_file() or src.is_symlink() or src.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("GOLD_LOCAL_REGULAR_BOUNDED_INPUT_REQUIRED")
    if out.exists() or out.is_symlink():
        raise FileExistsError("GOLD_REFUSE_TO_OVERWRITE_NEWS_EXPORT")
    data = src.read_bytes()
    payload = json.loads(data.decode("utf-8-sig"))
    now = exported_at_utc or datetime.now(timezone.utc).isoformat()
    rows = convert_events(payload, exported_at_utc=now)
    encoded = "".join(json.dumps(r, sort_keys=True, ensure_ascii=False, allow_nan=False)
                      + "\n" for r in rows).encode("utf-8")
    fd = os.open(out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
    return {
        "version": "gold.newsitem.local.export.receipt.v1",
        "source_json_sha256": _digest(data),
        "output_jsonl_sha256": _digest(encoded),
        "input_event_count": len(payload["events"] if isinstance(payload, dict) else payload),
        "exported_record_count": len(rows),
        "input_source": "OPERATOR_PROVIDED_AUTHORIZED_LOCAL_EXPORT",
        "full_history_or_pagination_verified": False,
        "live_collector_verified": False,
        "first_live_receipt_proven": False,
        "edit_history_verified": False,
        "external_license_verified": False,
        "execution_permitted": False,
        "external_requests": 0,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", required=True, help="local authorized JSON NewsEvent export")
    p.add_argument("--out", required=True, help="new local JSONL path; never overwrites")
    args = p.parse_args()
    print(json.dumps(export(args.input, args.out), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
