"""Gold NewsItem JSONL -> audited S3 retrospective features -> B+ NO_TRADE gate.

This adapter reads only a previously *authorized local export*. It contains no
DB credentials, HTTP client, Telegram session, model approval, or order client.
All Gold articles remain RETROSPECTIVE_NOT_PIT_VERIFIED regardless of an
upstream self-reported telegramVerified flag.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path

from services.trading.bplus.news_bridge.gold import GoldArchive, UPSTREAM
from services.trading.bplus.validation import content_hash
from services.trading.bplus.w3.shadow import input_gate
from services.trading.bplus.quant.contract import timestamp

MAX_BYTES = 256 * 1024 * 1024
MAX_ROWS = 200000


def audit_gold_jsonl(path, asof):
    now = timestamp(asof)
    source = Path(path)
    if not source.is_file() or source.is_symlink() or source.stat().st_size > MAX_BYTES:
        raise ValueError("S3_BOUNDED_REGULAR_LOCAL_EXPORT_REQUIRED")
    digest = hashlib.sha256()
    rows = []
    with source.open("rb") as stream:
        for line_number, line in enumerate(stream, start=1):
            if line_number > MAX_ROWS or len(line) > 256 * 1024:
                raise ValueError("S3_BOUNDED_JSONL_ROWS_REQUIRED")
            digest.update(line)
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except (ValueError, UnicodeDecodeError) as exc:
                raise ValueError("S3_INVALID_JSONL_AT_LINE_" + str(line_number)) from exc
            if not isinstance(record, dict):
                raise ValueError("S3_JSON_OBJECT_REQUIRED")
            rows.append(record)
    archive = GoldArchive(rows)
    status = archive.status()
    values, meta = archive.at(now.isoformat())
    # A rejected or conflicting record contaminates the exported batch.
    # Keep rejection counts for forensic inspection, but publish NO features.
    if status["rejected"]:
        values = {}
        meta = {"events": []}
    # Upstream repository timestamp and editorial classification cannot prove
    # a source message was available with this exact content at decision time.
    if any(v.get("role") != "RETROSPECTIVE_NOT_PIT_VERIFIED" for v in values.values()):
        raise ValueError("S3_UNAUTHORIZED_PIT_PROMOTION")
    if any(v.get("status") not in
           ("UNKNOWN_REVISION_OR_ACQUISITION_HISTORY",
            "EDITORIAL_HEURISTIC_NOT_CALIBRATED_PROBABILITY") for v in values.values()):
        raise ValueError("S3_UNRECOGNIZED_FEATURE_STATUS")
    reasons = Counter(r.get("reason", "UNKNOWN") for r in status["rejected"])
    rows_unknown = sum(
        r.get("originMode") == "UNKNOWN" or
        r.get("revisionHistory") == "UNKNOWN_REVISION_HISTORY" for r in archive.rows
    )
    verified_telegram_flags = sum(r.get("telegramVerified") is True for r in archive.rows)
    # This is explicitly not a live feature observation. Even if the Gold export
    # included true Telegram DB flags, first-receipt custody is not verified.
    eligible = [r for r in archive.rows if r["available_at"] and
                timestamp(r["available_at"]) <= now and timestamp(r["publishedAt"]) <= now]
    if eligible:
        latest = max(eligible, key=lambda x: (x["available_at"], x["record_hash"]))
        news_input = {
            "observed_at_utc": latest["publishedAt"],
            "published_at_utc": latest["publishedAt"],
            "received_at_utc": latest["receivedAt"],
            "available_at_utc": latest["available_at"],
            "source_id": "GOLD_LOCAL_AUTHORIZED_EXPORT_UNVERIFIED",
            "source_hash": digest.hexdigest(),
            "version": "s3.gold.readonly.audit.v1",
            "event_id": "GOLD_UNVERIFIED_RETROSPECTIVE",
            "pit_verified": False,
            "instrument_role": "NEWS_CONTEXT_NOT_TRADING_APPROVED",
        }
        gate = input_gate({"news": news_input}, now.isoformat())
    else:
        gate = input_gate({}, now.isoformat())
    if gate["execution_permitted"] is not False or gate["quantity"] != 0 or gate["side"] != "FLAT":
        raise ValueError("S3_NEWS_MUST_NEVER_ENABLE_TRADING")
    result = {
        "version": "s3.gold.readonly.audit.v1",
        "upstream_code_pin": UPSTREAM,
        "input_sha256": digest.hexdigest(),
        "asof_utc": now.isoformat(),
        "input_rows": len(rows),
        "accepted_rows": len(archive.rows),
        "rejected_rows": len(status["rejected"]),
        "rejection_reasons": dict(sorted(reasons.items())),
        "rows_without_complete_acquisition_revision_proof": rows_unknown,
        "verified_telegram_flags_in_export": verified_telegram_flags,
        "asof_candidate_rows": len(eligible),
        "retrospective_features": len(values),
        "feature_vector_sha256": content_hash(values),
        "event_groups": len(meta["events"]),
        "gold_bridge_live_connected": False,
        "live_first_receipt_attested": False,
        "content_revision_chain_attested": False,
        "complete_historical_coverage_attested": False,
        "news_pit_verified": False,
        "news_model_approved": False,
        "research_status": (
            "QUARANTINED_EXPORT" if status["rejected"] else
            "RETROSPECTIVE_UNVERIFIED_ONLY" if rows else
            "BLOCKED_NO_REAL_NEWS_INPUT"
        ),
        "shadow_input_gate": gate,
        "external_requests": 0,
        "account_requests": 0,
        "external_orders": 0,
        "approved_models": 0,
        "execution_permitted": False,
    }
    result["receipt_hash"] = content_hash(result)
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", required=True)
    p.add_argument("--asof", required=True)
    p.add_argument("--out", required=True)
    args = p.parse_args(argv)
    output = Path(args.out)
    if output.exists() or output.is_symlink():
        raise ValueError("S3_NEW_OUTPUT_RECEIPT_REQUIRED")
    result = audit_gold_jsonl(args.input, args.asof)
    output.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as writer:
        json.dump(result, writer, indent=2, sort_keys=True)
        writer.write("\n")
        writer.flush()
        os.fsync(writer.fileno())
    print(json.dumps({"status": result["research_status"], "records": result["input_rows"],
                      "features": result["retrospective_features"],
                      "receipt_hash": result["receipt_hash"],
                      "execution_permitted": False}, sort_keys=True))


if __name__ == "__main__":
    main()
