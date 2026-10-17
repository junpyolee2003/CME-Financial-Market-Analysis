"""Actual ProgramGarden SDK HTTPRequestNode -> W3 audited storage + W2 RiskGate.

Synthetic QA, localhost only, no broker accounts, no live data, no promotions.
This is a finite loopback portability test; NOT desktop-hosted/cloud verification.
"""
import asyncio
import json
import secrets
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from programgarden import WorkflowExecutor
from services.trading.bplus.w3.supervisor import open_runtime
from services.trading.bplus.w3.audit_verify import verify
from services.trading.bplus.w2.server import LoopbackServer, context_to_wire
from services.trading.bplus.w2.contracts import make_request
from services.trading.bplus.w1.qa import T, qa_event, qa_inputs, qa_registry
from services.trading.bplus.validation import content_hash


async def main():
    with tempfile.TemporaryDirectory(prefix="w3-pg-hybrid-") as directory:
        path = Path(directory)
        ledger = path / "synthetic_qa.sqlite3"
        runtime = open_runtime(
            ledger, role="SYNTHETIC_QA", owner="W3-PG-OFFLINE-QA",
            now=T, initialize=True, registry=[qa_registry()],
            lease_seconds=3600, integrity_every=100,
        )
        capability = secrets.token_hex(32)  # never printed / written to the repo
        server = LoopbackServer(
            ("127.0.0.1", 0), runtime, capability=capability,
            snapshot_root=path / "snapshots",
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        executor = WorkflowExecutor(allow_code_node=True)
        cases = []
        outputs = []
        frames, layers, bridge = qa_inputs()
        event = qa_event(identity="w3-pg-process")
        process = {
            "event": event,
            "context": context_to_wire({
                "frames": frames, "layers": layers, "bridge": bridge,
            }),
        }
        requests = [
            ("STATUS", "w3-status", {}),
            ("PROCESS", "w3-pg-process", process),
            ("PROCESS", "w3-pg-process", process),
            ("KILL", "w3-kill", {"at_utc": T.isoformat()}),
            ("SNAPSHOT", "w3-snapshot", {}),
        ]
        try:
            for index, (operation, request_id, payload) in enumerate(requests):
                request = make_request(
                    operation, payload, role=runtime.role,
                    request_id=request_id, manifest_hash=runtime.manifest_hash,
                )
                workflow = {
                    "id": "w3-locked-offline-hybrid",
                    "version": "1.0.0",
                    "name": "W3 synthetic local audited research only",
                    "nodes": [
                        {"id": "start", "type": "StartNode"},
                        {"id": "rpc", "type": "HTTPRequestNode", "method": "POST",
                         "url": "http://127.0.0.1:" + str(server.server_address[1]) + "/w2/v1",
                         "body": request,
                         "headers": {"X-W2-Local-Capability": capability},
                         "auth_required": False, "timeout_seconds": 15},
                    ],
                    "edges": [{"from": "start", "to": "rpc"}],
                    "credentials": [],
                }
                validation = executor.validate(workflow)
                if not validation.is_valid:
                    raise RuntimeError("W3_LOCAL_PG_SCHEMA_REJECTED")
                job = await executor.execute(
                    workflow, context_params={"dry_run": True, "max_cycles": 1},
                    storage_dir=str(path / ("sdk-" + str(index))),
                )
                await asyncio.wait_for(job._task, 30)
                node = job.get_state()["nodes"]["rpc"]
                response = node["outputs"]
                if node["state"] != "completed" or response.get("status_code") != 200 or not response.get("success"):
                    raise RuntimeError("W3_LOCAL_PG_RPC_FAILED")
                body = response["response"]
                if isinstance(body, str):
                    body = json.loads(body)
                assert body["execution_permitted"] is False
                assert body["cloud_state"] == "CLOUD_HOSTING_PENDING_COUPON"
                outputs.append(body)
                cases.append({
                    "operation": operation + ("_REPLAY" if index == 2 else ""),
                    "passed": True, "response_hash": content_hash(body),
                })
            assert outputs[1] == outputs[2], "W3_DUPLICATE_REQUEST_REPLAY_CHANGED_RESULT"
            assert outputs[1]["payload"]["decision"]["quantity"] > 1  # synthetic QA ONLY
            assert outputs[3]["payload"]["halted"] is True
            assert outputs[4]["payload"]["backup_method"] == "SQLITE_BACKUP_API_COMMITTED_WAL_INCLUDED"
            snapshot = runtime.broker.snapshot()
            assert snapshot["state"]["halted"] and snapshot["fills"] == []
            checkpoint = runtime.store.checkpoint()
            assert checkpoint["integrity"] == ["ok"] and checkpoint["consistent"]
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)
            runtime.store.close()
        audit = verify(Path(str(ledger) + ".audit.jsonl"))
        assert audit["unclosed_transactions"] == []
        assert audit["main_size_decreases"] == []
        assert audit["successful_events"] == 1
        assert audit["verified_checkpoints"] == 1
        result = {
            "version": "w3.pg.local.hybrid.qa.v1",
            "scope": "SYNTHETIC_QA_ONLY",
            "status": "PASS_LOCAL_SDK_ONLY",
            "cases": cases, "passed": len(cases), "failed": 0,
            "w3_integrity": checkpoint["integrity"],
            "w3_audit_records": audit["records"],
            "w3_transactions_unclosed": 0,
            "w3_checkpoint_verified": 1,
            "broker_nodes": 0, "external_account_requests": 0,
            "external_orders": 0, "model_approvals": 0,
            "desktop_import_verified": False, "hosted_programgarden_verified": False,
            "versioned_store_entrypoint": "w3.supervisor.open_runtime",
            "actual_supervisor_cli_executed": False,
            "execution_permitted": False,
        }
        result["receipt_hash"] = content_hash(result)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())

