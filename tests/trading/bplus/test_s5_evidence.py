"""No broker access; all fake receipts are clearly synthetic."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import pytest

from services.trading.bplus.quant.s5_evidence import (
    canonical_hash, evaluate_forward_capture, utc_timestamp,
)


def fixtures():
    frozen = {
        "version": "s5.preregistration.v1",
        "source_commit": "1" * 40,
        "model_sha256": "2" * 64,
        "features_sha256": "3" * 64,
        "risk_sha256": "4" * 64,
        "strategy_sha256": "5" * 64,
        "evaluation_protocol_sha256": "6" * 64,
        "frozen_at_utc": "2026-10-17T00:00:00Z",
        "exposure_index_sha256": canonical_hash(["synthetic-historical-exposed-bar"]),
        "approved_models": 0,
        "execution_permitted": False,
    }
    row = {
        "bar_id": "synthetic-test-new-bar-1",
        "contract": "MNQZ26",
        "bar_closed_at_utc": "2026-10-19T22:01:00Z",
        "first_received_at_utc": "2026-10-19T22:01:02Z",
        "source_id": "SYNTHETIC_UNIT_TEST_NOT_REAL_FEED",
        "completed_bar": True,
        "data_sha256": "7" * 64,
    }
    capture = {
        "version": "s5.forward.capture.v1",
        "frozen_policy_sha256": canonical_hash(frozen),
        "source_role": "ACTUAL_CME_MNQ_CONTRACT",
        "execution_permitted": False,
        "records": [row],
    }
    return frozen, capture


def evaluate(policy, capture, exposed=("synthetic-historical-exposed-bar",)):
    return evaluate_forward_capture(policy, capture, exposed_bar_ids=exposed,
                                    evaluated_at_utc="2026-10-20T00:00:00Z")


def test_empty_capture_stays_blocked():
    p, c = fixtures()
    c["records"] = []
    r = evaluate(p, c)
    assert r["status"] == "BLOCKED_NO_INDEPENDENT_OOS"
    assert "NEW_INDEPENDENT_OOS_ROWS_ZERO" in r["blockers"]
    assert not r["execution_permitted"] and r["approved_models"] == 0


def test_synthetic_good_metadata_only_requests_external_review_not_approval():
    p, c = fixtures()
    r = evaluate(p, c)
    assert r["status"] == "PROVISIONAL_EXTERNAL_CUSTODY_REVIEW_REQUIRED"
    assert r["chronology_eligible_rows"] == 1
    assert not r["claims_actual_data_authenticated"]
    assert not r["claims_independent_evaluation_complete"]
    assert r["approved_strategies"] == 0 and not r["execution_permitted"]
    assert r["receipt_hash"] == canonical_hash({k:v for k,v in r.items() if k != "receipt_hash"})


@pytest.mark.parametrize("field,value,expected", [
    ("completed_bar", False, "INCOMPLETE_BAR"),
    ("contract", "QQQZ26", "MNQ_CONTRACT_REQUIRED"),
    ("data_sha256", "spoof", "ROW_PROVENANCE_HASH_REQUIRED"),
    ("bar_closed_at_utc", "2026-10-16T22:01:00Z", "NOT_NEW_CHRONOLOGICAL_FORWARD"),
    ("first_received_at_utc", "2026-10-19T21:59:00Z", "NOT_NEW_CHRONOLOGICAL_FORWARD"),
    ("first_received_at_utc", "2026-10-21T22:01:02Z", "NOT_NEW_CHRONOLOGICAL_FORWARD"),
    ("bar_closed_at_utc", "2026-10-19T22:01:00+09:00", "INVALID_UTC_EVENT_TIME"),
])
def test_bad_record_blocks(field,value,expected):
    p,c=fixtures();c["records"][0][field]=value
    assert expected in " ".join(evaluate(p,c)["blockers"])


def test_exposed_or_duplicate_bar_ids_block():
    p,c=fixtures()
    assert "REUSED_OR_EXPOSED_BAR_ID" in " ".join(evaluate(p,c,("synthetic-test-new-bar-1",))["blockers"])
    c["records"].append(deepcopy(c["records"][0]))
    assert "REUSED_OR_EXPOSED_BAR_ID" in " ".join(evaluate(p,c)["blockers"])


def test_changed_policy_or_proxy_capture_blocks():
    p,c=fixtures()
    p["strategy_sha256"] = "f"*64
    assert "POLICY_HASH_MISMATCH" in evaluate(p,c)["blockers"]
    p,c=fixtures();c["source_role"]="BINANCE_PROXY"
    assert "ACTUAL_MNQ_SOURCE_NOT_VERIFIED" in evaluate(p,c)["blockers"]


@pytest.mark.parametrize("bad", ["2026-10-17T00:00:00", "2026-10-17T09:00:00+09:00", "nope", None])
def test_only_explicit_utc_timestamps(bad):
    with pytest.raises(ValueError,match="S5_UTC_TIMESTAMP"):
        utc_timestamp(bad)


def test_unfrozen_policy_rejected_not_promoted():
    p,c=fixtures();p["execution_permitted"]=True
    with pytest.raises(ValueError,match="S5_UNAPPROVED_POLICY_REQUIRED"):
        evaluate(p,c)


def test_empty_exposure_index_cannot_claim_provisional_forward():
    p, c = fixtures()
    r = evaluate(p, c, ())
    assert r["status"] == "BLOCKED_NO_INDEPENDENT_OOS"
    assert "EMPTY_HISTORICAL_EXPOSURE_INDEX" in r["blockers"]
    assert "UNFROZEN_OR_CHANGED_EXPOSURE_INDEX" in r["blockers"]


def test_swapped_historical_exposure_index_blocks_without_dropping_rows():
    p, c = fixtures()
    r = evaluate(p, c, ("synthetic-other-exposed-bar",))
    assert "UNFROZEN_OR_CHANGED_EXPOSURE_INDEX" in r["blockers"]
    assert r["chronology_eligible_rows"] == 1
    assert r["approved_models"] == 0 and not r["execution_permitted"]


def test_duplicate_historical_exposure_list_blocks():
    p, c = fixtures()
    r = evaluate(p, c, ("synthetic-historical-exposed-bar", "synthetic-historical-exposed-bar"))
    assert "DUPLICATE_HISTORICAL_EXPOSURE_ID" in r["blockers"]


def test_missing_freeze_exposure_hash_fails_closed():
    p, c = fixtures()
    p.pop("exposure_index_sha256")
    with pytest.raises(ValueError, match="S5_FROZEN_EXPOSURE_INDEX_HASH_REQUIRED"):
        evaluate(p, c)
