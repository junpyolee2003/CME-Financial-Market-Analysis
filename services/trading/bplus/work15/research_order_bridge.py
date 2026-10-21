"""Work15 step 1: frozen research signal -> existing LS paper order adapter.

The research service remains unchanged and non-transmitting. This boundary
does not infer a quote, account, approval, or SDK request from model output.
Only an operator-provided, broker-validated SDK block and live admission can
invoke the existing signed transport path. One prediction cannot issue twice.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from dataclasses import dataclass
from typing import Any, Mapping

from .ls_demo_sdk_adapter import LSDEMOAdapter
from .ls_live_admission import LiveAdmission, LiveAdmissionBlocked


class ResearchSignalBlocked(PermissionError):
    pass


@dataclass(frozen=True)
class OrderCandidate:
    command_id: str
    inference_id: str
    contract: str
    side: str
    quantity: int
    stop_points: float
    target_points: float
    horizon_minutes: int
    feature_hash: str
    model_release_id: str = 'legacy'
    model_release_hash: str = ''
    limit_price: float | None = None


def _aware_datetime(value: Any) -> datetime:
    """Both HTTP JSON ISO strings and the in-process pd.Timestamp envelope work."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    raise TypeError("TIMESTAMP_TYPE_INVALID")


def _sha(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def candidate_from_inference(response: Mapping[str, Any], *, expected_contract: str) -> OrderCandidate | None:
    """Admit only a fresh, provenance-bearing SHADOW research observation.

    No price or order type is fabricated. HOLD intentionally generates no
    candidate. A candidate is NOT an authorization to transmit.
    """
    if not isinstance(response, Mapping) or response.get("status") != "INFERRED" or response.get("ready") is not True:
        raise ResearchSignalBlocked("INFERENCE_NOT_READY")
    if response.get("schema_version") != "work15.http.v1" or response.get("execution_permitted") is not False:
        raise ResearchSignalBlocked("RESEARCH_ENVELOPE_INVALID")
    if response.get("approved_strategies") != 0 or response.get("operational_quantity") != 0:
        raise ResearchSignalBlocked("RESEARCH_POLICY_INVALID")
    try:
        now = datetime.now(timezone.utc)
        generated = _aware_datetime(response["generated_at"])
        expires = _aware_datetime(response["valid_until"])
        if generated.tzinfo is None or expires.tzinfo is None or not (0 <= (now-generated).total_seconds() <= 30 and now <= expires):
            raise ValueError("stale")
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ResearchSignalBlocked("STALE_OR_UNDATED_INFERENCE") from None
    result = response.get("result")
    if not isinstance(result, Mapping) or result.get("mode") != "SHADOW" or result.get("execution_permitted") is not False:
        raise ResearchSignalBlocked("SHADOW_ONLY")
    source = result.get("source")
    if not isinstance(source, Mapping) or source.get("contract") != expected_contract or source.get("kind") != "LS_DEMO_SHADOW_RECEIPT":
        raise ResearchSignalBlocked("CONTRACT_OR_SOURCE_MISMATCH")
    try:
        bar_end = datetime.fromisoformat(source["last_completed_bar_at"].replace("Z", "+00:00"))
        decision = datetime.fromisoformat(result["decision_at"].replace("Z", "+00:00"))
        if bar_end.tzinfo is None or decision.tzinfo is None or not (
            0 <= (now-bar_end).total_seconds() <= 120 and 0 <= (now-decision).total_seconds() <= 120
        ):
            raise ValueError("stale")
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ResearchSignalBlocked("STALE_OR_UNDATED_MARKET_DATA") from None
    inference_id = response.get("inference_id")
    feature_hash = result.get("feature_hash")
    hashes = result.get("model_hashes")
    if not isinstance(inference_id, str) or len(inference_id) < 16:
        raise ResearchSignalBlocked("INFERENCE_ID_MISSING")
    if not isinstance(feature_hash, str) or len(feature_hash) != 64 or any(c not in "0123456789abcdef" for c in feature_hash):
        raise ResearchSignalBlocked("FEATURE_PROVENANCE_INVALID")
    if not isinstance(hashes, list) or not hashes or any(not isinstance(h, Mapping) or not isinstance(h.get("sha256"), str) or len(h["sha256"]) != 64 for h in hashes):
        raise ResearchSignalBlocked("MODEL_PROVENANCE_INVALID")
    signal = result.get("research_signal")
    if not isinstance(signal, Mapping):
        raise ResearchSignalBlocked("SIGNAL_MISSING")
    side = signal.get("side")
    if side == "HOLD":
        return None
    if side not in ("LONG", "SHORT"):
        raise ResearchSignalBlocked("SIDE_INVALID")
    measures = (signal.get("stop_points"), signal.get("target_points"))
    if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in measures):
        raise ResearchSignalBlocked("PROTECTIVE_LEVELS_INVALID")
    horizon = signal.get("horizon_minutes")
    if type(horizon) is not int or horizon <= 0:
        raise ResearchSignalBlocked("HORIZON_INVALID")
    command_id = _sha(["WORK15_ORDER_V1", inference_id, feature_hash, expected_contract, side])
    release_id=result.get('model_release_id','legacy')
    release_hash=result.get('model_release_hash','')
    if (not isinstance(release_id,str) or not 1<=len(release_id)<=80 or
        not isinstance(release_hash,str) or (release_hash and
        (len(release_hash)!=64 or any(c not in '0123456789abcdef' for c in release_hash)))):
        raise ResearchSignalBlocked('MODEL_RELEASE_PROVENANCE_INVALID')
    return OrderCandidate(command_id, inference_id, expected_contract, "BUY" if side == "LONG" else "SELL", 1, float(measures[0]), float(measures[1]), horizon, feature_hash,release_id,release_hash)


async def submit_candidate(
    candidate: OrderCandidate,
    *,
    sdk_block: Any,
    attested_side_codes: Mapping[str, str],
    adapter: LSDEMOAdapter,
    admission: LiveAdmission,
) -> dict[str, Any]:
    """Only an externally attested broker-side order block may be submitted.

    The current research output is insufficient on its own to create a
    limit price, broker date, position-safe side or operating authority.
    """
    if not isinstance(candidate, OrderCandidate) or not isinstance(adapter, LSDEMOAdapter):
        raise ResearchSignalBlocked("INVALID_EXECUTION_BOUNDARY")
    if not isinstance(admission, LiveAdmission) or admission.scope != "LS_PAPER_ONLY":
        raise ResearchSignalBlocked("SIGNED_PAPER_ADMISSION_REQUIRED")
    if admission.expected_contract != candidate.contract:
        raise ResearchSignalBlocked("CONTRACT_MISMATCH")
    if not hasattr(sdk_block, "model_dump"):
        raise ResearchSignalBlocked("SDK_BLOCK_REQUIRED")
    block = sdk_block.model_dump(mode="python")
    if block.get("IsuCodeVal") != candidate.contract or block.get("FutsOrdTpCode") != "1":
        raise ResearchSignalBlocked("WRONG_ORDER_TYPE_OR_CONTRACT")
    if not isinstance(attested_side_codes, Mapping) or set(attested_side_codes) != {"BUY", "SELL"} or (
        not all(isinstance(v, str) and v for v in attested_side_codes.values())
        or attested_side_codes["BUY"] == attested_side_codes["SELL"]
    ):
        raise ResearchSignalBlocked("ATTESTED_SIDE_ENUM_MAP_REQUIRED")
    if block.get("BnsTpCode") != attested_side_codes[candidate.side]:
        raise ResearchSignalBlocked("SIGNAL_SIDE_MISMATCH")
    # Execution must not persist a malformed risk plan or transmit a candidate
    # whose protective levels were altered after inference.
    if (type(candidate.quantity) is not int or candidate.quantity < 1 or
        type(candidate.horizon_minutes) is not int or candidate.horizon_minutes < 1 or
        any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0
            for v in (candidate.stop_points, candidate.target_points))):
        raise ResearchSignalBlocked("CANDIDATE_PROTECTION_INVALID")
    if block.get("OrdQty") != candidate.quantity:
        raise ResearchSignalBlocked("ORDER_QUANTITY_MISMATCH")
    # Persist the entry's own risk plan before any SDK transmission. Later
    # model activation/rollback must never overwrite this command's plan.
    if adapter.journal is None:
        raise ResearchSignalBlocked('PRIVATE_BROKER_JOURNAL_REQUIRED')
    adapter.journal.pin_entry_risk(candidate.command_id,dict(
        contract=candidate.contract,side=candidate.side,quantity=candidate.quantity,
        stop_points=candidate.stop_points,target_points=candidate.target_points,
        horizon_minutes=candidate.horizon_minutes,inference_id=candidate.inference_id,
        feature_hash=candidate.feature_hash,model_release_id=candidate.model_release_id,
        model_release_hash=candidate.model_release_hash))
    # Existing adapter validates all 15 gates, signed journal release,
    # limits, tick-size, date, and no pending unknown commands.
    return await adapter.execute_with_attested_gate(
        "NEW", candidate.command_id, sdk_block, gate=admission
    )

