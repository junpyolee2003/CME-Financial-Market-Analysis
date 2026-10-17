"""S5: conservative, broker-free screening for genuinely NEW forward captures.

A positive screening result requests independent custody/review; it never
approves strategy performance, model promotion, or account execution.
Metadata in a JSON manifest is not proof of an exchange or a live feed.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
import re


HEX64 = re.compile(r"^[a-f0-9]{64}$")
HEX40 = re.compile(r"^[a-f0-9]{40}$")


def canonical_hash(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def utc_timestamp(value):
    if not isinstance(value, str):
        raise ValueError("S5_UTC_TIMESTAMP_REQUIRED")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("S5_UTC_TIMESTAMP_REQUIRED") from exc
    if dt.tzinfo is None or dt.utcoffset().total_seconds() != 0:
        raise ValueError("S5_UTC_TIMESTAMP_REQUIRED")
    return dt.astimezone(timezone.utc)


def _valid_hex(value, pattern=HEX64):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _policy(policy):
    if not isinstance(policy, dict) or policy.get("version") != "s5.preregistration.v1":
        raise ValueError("S5_FROZEN_POLICY_REQUIRED")
    if not _valid_hex(policy.get("source_commit"), HEX40):
        raise ValueError("S5_SOURCE_COMMIT_REQUIRED")
    for key in ("model_sha256", "features_sha256", "risk_sha256",
                "strategy_sha256", "evaluation_protocol_sha256"):
        if not _valid_hex(policy.get(key)):
            raise ValueError("S5_FROZEN_" + key.upper() + "_REQUIRED")
    if not _valid_hex(policy.get("exposure_index_sha256")):
        raise ValueError("S5_FROZEN_EXPOSURE_INDEX_HASH_REQUIRED")
    freeze = utc_timestamp(policy.get("frozen_at_utc"))
    if policy.get("execution_permitted") is not False or policy.get("approved_models") != 0:
        raise ValueError("S5_UNAPPROVED_POLICY_REQUIRED")
    return freeze


def evaluate_forward_capture(policy, capture, *, exposed_bar_ids, evaluated_at_utc):
    """Check chronology/identity only; never treat a user claim as attestation.

    exposed_bar_ids must be obtained from a frozen, independently reviewed
    exposure index; this function cannot certify its completeness.
    """
    freeze = _policy(policy)
    asof = utc_timestamp(evaluated_at_utc)
    if not isinstance(exposed_bar_ids, (list, tuple, set, frozenset)) or any(
        not isinstance(k, str) or not k for k in exposed_bar_ids
    ):
        raise ValueError("S5_EXTERNAL_EXPOSURE_INDEX_REQUIRED")
    if not isinstance(capture, dict):
        raise ValueError("S5_CAPTURE_OBJECT_REQUIRED")
    records = capture.get("records")
    blockers = []
    if capture.get("version") != "s5.forward.capture.v1":
        blockers.append("CAPTURE_VERSION_NOT_VERIFIED")
    if capture.get("frozen_policy_sha256") != canonical_hash(policy):
        blockers.append("POLICY_HASH_MISMATCH")
    if capture.get("source_role") != "ACTUAL_CME_MNQ_CONTRACT":
        blockers.append("ACTUAL_MNQ_SOURCE_NOT_VERIFIED")
    if capture.get("execution_permitted") is not False:
        blockers.append("EXECUTION_LOCK_NOT_PROVEN")
    if not isinstance(records, list):
        blockers.append("NO_VALID_FORWARD_RECORD_LIST")
        records = []
    if not records:
        blockers.append("NEW_INDEPENDENT_OOS_ROWS_ZERO")
    # Exposures MUST be pinned before collecting new forward observations.
    # Calling this function with an empty/replaced exposure index is not
    # independent holdout verification, even if bar IDs appear novel.
    exposed_ids = list(exposed_bar_ids)
    if not exposed_ids:
        blockers.append("EMPTY_HISTORICAL_EXPOSURE_INDEX")
    if len(exposed_ids) != len(set(exposed_ids)):
        blockers.append("DUPLICATE_HISTORICAL_EXPOSURE_ID")
    if canonical_hash(sorted(set(exposed_ids))) != policy["exposure_index_sha256"]:
        blockers.append("UNFROZEN_OR_CHANGED_EXPOSURE_INDEX")
    exposed = set(exposed_bar_ids)
    seen = set()
    previous_close = None
    clean = 0
    for index, row in enumerate(records):
        reasons = []
        if not isinstance(row, dict):
            blockers.append("INVALID_RECORD_" + str(index))
            continue
        rid = row.get("bar_id")
        if not isinstance(rid, str) or not rid:
            reasons.append("BAR_ID_REQUIRED")
        elif rid in seen or rid in exposed:
            reasons.append("REUSED_OR_EXPOSED_BAR_ID")
        if isinstance(rid, str): seen.add(rid)
        contract = row.get("contract")
        if not isinstance(contract, str) or re.fullmatch(r"MNQ[A-Z][0-9]{2}", contract) is None:
            reasons.append("MNQ_CONTRACT_REQUIRED")
        if row.get("completed_bar") is not True:
            reasons.append("INCOMPLETE_BAR")
        if not _valid_hex(row.get("data_sha256")):
            reasons.append("ROW_PROVENANCE_HASH_REQUIRED")
        if not isinstance(row.get("source_id"), str) or not row["source_id"].strip():
            reasons.append("SOURCE_ID_REQUIRED")
        try:
            close = utc_timestamp(row.get("bar_closed_at_utc"))
            received = utc_timestamp(row.get("first_received_at_utc"))
            if close <= freeze or received < close or received <= freeze or received > asof:
                reasons.append("NOT_NEW_CHRONOLOGICAL_FORWARD")
            if previous_close is not None and close <= previous_close:
                reasons.append("NONMONOTONIC_OR_DUPLICATE_BAR_TIME")
            previous_close = close
        except ValueError:
            reasons.append("INVALID_UTC_EVENT_TIME")
        if reasons:
            blockers.append("RECORD_" + str(index) + ":" + ",".join(sorted(set(reasons))))
        else:
            clean += 1
    if asof <= freeze:
        blockers.append("EVALUATED_BEFORE_POLICY_FREEZE")
    result = {
        "version": "s5.forward.screen.v1",
        "status": "BLOCKED_NO_INDEPENDENT_OOS" if blockers else "PROVISIONAL_EXTERNAL_CUSTODY_REVIEW_REQUIRED",
        "blockers": blockers if blockers else [
            "EXTERNAL_SOURCE_AND_EXPOSURE_CUSTODY_NOT_ATTESTED",
            "NO_INDEPENDENT_STATISTICAL_PERFORMANCE_REVIEW",
        ],
        "provided_records": len(records),
        "chronology_eligible_rows": clean,
        "policy_hash": canonical_hash(policy),
        "capture_hash": canonical_hash(capture),
        "exposure_index_supplied_count": len(exposed),
        "exposure_index_sha256": canonical_hash(sorted(exposed)),
        "source_attestation_verified": False,
        "claims_actual_data_authenticated": False,
        "claims_independent_evaluation_complete": False,
        "approved_models": 0,
        "approved_strategies": 0,
        "execution_permitted": False,
        "external_orders": 0,
    }
    result["receipt_hash"] = canonical_hash(result)
    return result
