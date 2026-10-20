"""Strict in-process MNQ initial-margin evidence adapter (no broker network calls).

This module does not attest margin by itself. An existing trusted broker
provider must supply a contract-specific, time-bounded margin record.
Position-level maintenance/consignment margin is never accepted as a
per-contract initial margin quote.
"""
from collections.abc import Mapping
from datetime import datetime, timezone
from .dynamic_sizing import SizingBlocked, money

def verified_mnq_initial_margin(record: Mapping, *, expected_contract: str,
                                now: datetime | None = None):
    if not isinstance(record, Mapping):
        raise SizingBlocked("MARGIN_EVIDENCE_REQUIRED")
    source=record.get("source")
    if source=="OPERATOR_APPROVED_LS_HTS_MARGIN_20261020":
        # User-provided LS HTS MNQZ26 product screen, dated 2026-10-20.
        # Explicitly a time-limited reference, NOT a live broker API quote.
        from zoneinfo import ZoneInfo
        from decimal import Decimal
        current=now or datetime.now(timezone.utc)
        expiry=datetime(2026,11,20,tzinfo=ZoneInfo("Asia/Seoul"))
        if (expected_contract!="MNQZ26" or
            record.get("operator_approved") is not True or
            current>=expiry or
            record.get("contract")!="MNQZ26" or
            record.get("currency")!="USD" or
            record.get("basis")!="PER_CONTRACT_INITIAL" or
            money(record.get("amount_usd"),"MARGIN")!=Decimal("4637")):
            raise SizingBlocked("APPROVED_MARGIN_REFERENCE_EXPIRED_OR_INVALID")
        return Decimal("4637")
    if source != "LS_DEMO_CONTRACT_INITIAL_MARGIN":
        raise SizingBlocked("MARGIN_SOURCE_UNVERIFIED")
    if record.get("broker_verified") is not True:
        raise SizingBlocked("MARGIN_ATTESTATION_REQUIRED")
    if record.get("contract") != expected_contract or not expected_contract.startswith("MNQ"):
        raise SizingBlocked("MARGIN_CONTRACT_MISMATCH")
    if record.get("currency") != "USD" or record.get("basis") != "PER_CONTRACT_INITIAL":
        raise SizingBlocked("MARGIN_UNIT_OR_BASIS_INVALID")
    value=money(record.get("amount_usd"),"MARGIN")
    if value <= 0:
        raise SizingBlocked("MARGIN_MUST_BE_POSITIVE")
    stamp=record.get("observed_at")
    if not isinstance(stamp,str):
        raise SizingBlocked("MARGIN_TIMESTAMP_REQUIRED")
    try:
        observed=datetime.fromisoformat(stamp.replace("Z","+00:00"))
    except ValueError:
        raise SizingBlocked("MARGIN_TIMESTAMP_INVALID") from None
    current=now or datetime.now(timezone.utc)
    if observed.tzinfo is None or current.tzinfo is None:
        raise SizingBlocked("MARGIN_TIMEZONE_REQUIRED")
    age=(current-observed).total_seconds()
    if not 0 <= age <= 300:
        raise SizingBlocked("MARGIN_QUOTE_STALE")
    return value
