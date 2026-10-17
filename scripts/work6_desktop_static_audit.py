"""Compare an exported PG workflow with the hash-pinned Work3 locked source.

File-only static audit. Never executes CodeNode, imports a SDK, contacts an
executor, reads accounts, or promotes a desktop/runtime/25-gate claim.
"""
import argparse
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import io
import json
import os
from pathlib import Path
from zipfile import ZipFile

WORK3_SHA256 = "539fdd59feee00bb34e98db4f1add60b659cc0aba427c7a2a44243a286291543"
SOURCE_MEMBER = "pg-workflows/work3_locked_gate_0.json"


def _read(path, limit):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("BOUNDED_REGULAR_FILE_REQUIRED")
    return path.read_bytes()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode()


def _projection(workflow):
    if not isinstance(workflow, dict):
        raise ValueError("WORKFLOW_OBJECT_REQUIRED")
    allowed = {"id", "version", "name", "description", "nodes", "edges", "credentials", "notes"}
    if set(workflow) - allowed:
        raise ValueError("UNKNOWN_WORKFLOW_FIELDS_OR_SCHEDULING")
    if workflow.get("credentials") != []:
        raise ValueError("CREDENTIALS_MUST_BE_EMPTY")
    if "version" in workflow and workflow["version"] != "1.0.0":
        raise ValueError("UNREVIEWED_WORKFLOW_VERSION")
    nodes = workflow.get("nodes")
    if not isinstance(nodes, list) or len(nodes) != 2:
        raise ValueError("EXACTLY_TWO_LOCKED_NODES_REQUIRED")
    projected = []
    for node in nodes:
        if not isinstance(node, dict) or set(node) - {"id", "type", "code", "data", "position", "size"}:
            raise ValueError("UNKNOWN_NODE_FIELDS")
        projected.append({k: node[k] for k in ("id", "type", "code", "data") if k in node})
    if sorted((n.get("id", ""), n.get("type", "")) for n in projected) != [
        ("gate", "CodeNode"), ("start", "StartNode")
    ]:
        raise ValueError("LOCKED_NODE_IDENTITIES_REQUIRED")
    if workflow.get("edges") != [{"from": "start", "to": "gate"}]:
        raise ValueError("LOCKED_START_GATE_EDGE_REQUIRED")
    return {"nodes": sorted(projected, key=lambda n: n["id"]), "edges": workflow["edges"], "credentials": []}


def audit(bundle, exported):
    raw = _read(bundle, 512 * 1024 * 1024)
    if sha256(raw).hexdigest() != WORK3_SHA256:
        raise ValueError("WORK3_PINNED_BUNDLE_HASH_MISMATCH")
    with ZipFile(io.BytesIO(raw)) as archive:
        member = archive.getinfo(SOURCE_MEMBER)
        if member.file_size > 1024 * 1024:
            raise ValueError("BOUNDED_SOURCE_REQUIRED")
        original = archive.read(member)
    export_raw = _read(exported, 1024 * 1024)
    source_projection = _projection(json.loads(original))
    export_projection = _projection(json.loads(export_raw))
    equal = _canonical(source_projection) == _canonical(export_projection)
    now = datetime.now(timezone.utc)
    result = {
        "version": "work6.pg.static.equivalence.v1",
        "recorded_at_utc": now.isoformat(),
        "recorded_at_kst": now.astimezone(timezone(timedelta(hours=9))).isoformat(),
        "status": "PASS_STATIC_EQUIVALENCE_ONLY" if equal else "FAIL_STATIC_EQUIVALENCE",
        "bundle_sha256": WORK3_SHA256,
        "source_member": SOURCE_MEMBER,
        "source_sha256": sha256(original).hexdigest(),
        "export_sha256": sha256(export_raw).hexdigest(),
        "export_bytes": len(export_raw),
        "source_semantic_sha256": sha256(_canonical(source_projection)).hexdigest(),
        "export_semantic_sha256": sha256(_canonical(export_projection)).hexdigest(),
        "static_equivalence_verified": equal,
        "code_executed": False,
        "desktop_execution_verified": False,
        "hosted_execution_verified": False,
        "localhost_reachability_verified": False,
        "scheduling_verified": False,
        "gui_import_independently_observed": False,
        "broker_nodes": 0, "credentials": 0,
        "account_requests": 0, "external_orders": 0,
        "approved_models": 0, "approved_strategies": 0,
        "formal_gate_promotions": 0,
        "G_INT3": "BLOCKED", "execution_permitted": False,
    }
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--export", dest="exported", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    result = audit(args.bundle, args.exported)
    fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(result, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps(result))
    return 0 if result["static_equivalence_verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
