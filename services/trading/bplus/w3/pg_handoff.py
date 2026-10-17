"""Evidence-checked, NO_TRADE-only ProgramGarden decision handoff.

Consumes a *completed* W3 historical replay, not live feed or broker state.
No order transport, no account access, no model approval, no workflow import.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator

from ..validation import content_hash
from .audit_verify import verify
from .replay import logical_digest
from ..w2.replay import EXPECTED_CORE, EXPECTED_FORECAST
from ..w2.storage import sha256

REPLAY_STATUS = "PASS_FINITE_REPLAY_NOT_G_INT3_APPROVAL"
SCHEMA = Path(__file__).resolve().parents[4] / "docs/competition2026/decision.schema.json"


def _require(condition, label):
    if not condition:
        raise ValueError("W3_HANDOFF_" + label)


def build_handoff(report, audit, original, snapshot, restored, *, repo_commit, recorded_at_utc):
    """Only build a FLAT research envelope after independent evidence checks."""
    _require(isinstance(repo_commit, str) and re.fullmatch(r"[0-9a-f]{40}", repo_commit),
             "PINNED_REPO_COMMIT_REQUIRED")
    _require(report.get("report_hash") == content_hash({
        k: v for k, v in report.items() if k != "report_hash"
    }), "REPORT_HASH_MISMATCH")
    _require(report.get("version") == "w3.actual.replay.v1" and report.get("status") == REPLAY_STATUS
             and report.get("complete_replay") is True, "FROZEN_FULL_REPLAY_REQUIRED")
    _require(report.get("execution_permitted") is False and
             report.get("approved_models") == 0 and report.get("real_forward_rows") == 0,
             "RESEARCH_ONLY_LOCK_REQUIRED")
    replay = report.get("replay", {})
    _require(replay.get('core_result_hash') == EXPECTED_CORE and
             replay.get('forecast_trajectory_hash') == EXPECTED_FORECAST,
             'FROZEN_CORE_FORECAST_HASH_REQUIRED')
    _require(replay.get("actual_archive_rows_processed") == 2325 and
             replay.get("no_trade_decisions") == 2325 and
             replay.get("saved_model_forecasts") == 27900 and
             replay.get("strategy_candidates_evaluated") == 11625 and
             replay.get("fake_order_intents") == 0 and
             replay.get("fake_fills") == 0 and
             replay.get("execution_permitted") is False, "NO_TRADE_EVIDENCE_REQUIRED")
    _require(audit.get("tail_hash") == report.get("audit_tail_hash") and
             audit.get("unclosed_transactions") == [] and
             audit.get("main_size_decreases") == [] and
             audit.get("successful_events") == 2325 and
             audit.get("verified_checkpoints") == 24,
             "AUDIT_CHAIN_AND_CHECKPOINT_REQUIRED")
    _require(original == snapshot == restored ==
             report.get("pre_backup_state") == report.get("restored_state"),
             "LOGICAL_BACKUP_RESTORE_MISMATCH")
    timestamp = datetime.fromisoformat(recorded_at_utc.replace("Z", "+00:00"))
    _require(timestamp.tzinfo is not None, "UTC_TIMESTAMP_REQUIRED")
    _require(timestamp.utcoffset().total_seconds() == 0, "UTC_TIMESTAMP_REQUIRED")
    revision = replay.get("source", {}).get("source_data_hash")
    _require(isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{64}", revision),
             "FROZEN_DATA_HASH_REQUIRED")
    decision = {
        "schema_version": "1.0.0",
        "decision_id": "w3-research-" + report["report_hash"][:24],
        "decision_at_utc": timestamp.isoformat(),
        "mode": "RESEARCH",
        "contract": "MNQZ26",
        "market_data": {
            "source_role": "ACTUAL_CME_CONTRACT_DELAYED_HISTORY",
            "provider": "R1_FROZEN_RETROSPECTIVE",
            "quote_at_utc": None,
            "last_completed_bar_at_utc": None,
            "completed_bar": False,
            "actual_contract": True,
            "freshness_verified": False,
        },
        "macro_context": {
            "status": "RESEARCH_ONLY", "regime_label": None,
            "observed_as_of_utc": None, "event_gate_status": "UNKNOWN",
            "pit_verified": False,
            "notes": ["Live macro and news PIT evidence unavailable"],
        },
        "strategy": {
            "strategy_id": "NO_TRADE", "revision": "w3.research.handoff.v1",
            "selector_version": "w3.existing.bplus.no_trade",
            "approved_revision": False, "candidate_research_only": True,
        },
        "signal": {
            "side": "FLAT", "reason_code": "G_INT3_AND_STRATEGY_APPROVAL_BLOCKED",
            "quantity": 0, "stop_price": None, "target_price": None,
        },
        "risk": {
            "broker_demo_verified": False, "broker_positions_reconciled": False,
            "working_orders_reconciled": False,
            "protective_exit_capability_verified": False,
            "single_execution_owner": False, "one_time_user_armed": False,
            "hard_stop_active": False,
            "blockers": [
                "G_INT3_BLOCKED", "MODEL_NOT_APPROVED", "INDEPENDENT_OOS_MISSING",
                "LIVE_DATA_NOT_VERIFIED", "BROKER_RECONCILIATION_NOT_VERIFIED",
            ],
        },
        "provenance": {
            "repo_commit": repo_commit, "data_revision": revision,
            "backtest_status": "NOT_VALIDATED",
            "workflow_runtime": "SHADOW_PARITY",
            "recorded_at_utc": timestamp.isoformat(),
        },
        "execution_permitted": False,
    }
    Draft202012Validator(json.loads(SCHEMA.read_text())).validate(decision)
    result = {
        "version": "w3.beta.pg.safe.handoff.v1",
        "source_report_hash": report["report_hash"],
        "source_audit_tail_hash": audit["tail_hash"],
        "source_logical_state_hash": original["hash"],
        "audit_record_count": audit["records"],
        "full_replay_rows": 2325,
        "programgarden_import_verified": False,
        "hosted_programgarden_verified": False,
        "broker_nodes": 0, "account_requests": 0, "external_orders": 0,
        "execution_permitted": False,
        "decision": decision,
    }
    result["handoff_hash"] = content_hash(result)
    return result


def create(root, repo_commit):
    root = Path(root).resolve()
    required = ["w3_report.json", "transactions.audit.jsonl", "RETROSPECTIVE.sqlite3",
                "snapshot.sqlite3", "restored_qa.sqlite3"]
    _require(all((root / name).is_file() for name in required), "COMPLETE_ARTIFACTS_REQUIRED")
    report = json.loads((root / "w3_report.json").read_text())
    manifest_path = root / 'snapshot.sqlite3.manifest.json'
    _require(manifest_path.is_file(), 'SNAPSHOT_MANIFEST_REQUIRED')
    manifest = json.loads(manifest_path.read_text())
    _require(manifest == report.get('snapshot') and
             manifest.get('scope') == 'OFFLINE_QA_RESTORE_ONLY' and
             manifest.get('sha256') == sha256(root / 'snapshot.sqlite3') and
             manifest.get('bytes') == (root / 'snapshot.sqlite3').stat().st_size,
             'SNAPSHOT_IDENTITY_MISMATCH')
    audit = verify(root / "transactions.audit.jsonl")  # reverify, don't trust stale receipt
    states = [logical_digest(root / name) for name in
              ("RETROSPECTIVE.sqlite3", "snapshot.sqlite3", "restored_qa.sqlite3")]
    return build_handoff(
        report, audit, *states, repo_commit=repo_commit,
        recorded_at_utc=datetime.now(timezone.utc).isoformat()
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--replay-root", required=True)
    p.add_argument("--repo-commit", required=True)
    p.add_argument("--out", required=True)
    args = p.parse_args()
    output = Path(args.out)
    _require(not output.exists(), "NEW_OUTPUT_REQUIRED")
    # No partial success artifact on any evidence failure.
    result = create(args.replay_root, args.repo_commit)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write("\n")
    print(json.dumps({"status": "OFFLINE_RESEARCH_ONLY",
                      "handoff_hash": result["handoff_hash"],
                      "execution_permitted": False, "file": str(output)}, indent=2))


if __name__ == "__main__":
    main()

