"""Synthetic workflow fixtures only; no SDK/CodeNode execution or services."""
import copy
from hashlib import sha256
import json
from zipfile import ZipFile

import pytest
from scripts import work6_desktop_static_audit as audit


@pytest.fixture
def files(tmp_path, monkeypatch):
    workflow = {"id": "source", "version": "1.0.0", "name": "locked",
                "nodes": [{"id": "start", "type": "StartNode"},
                          {"id": "gate", "type": "CodeNode", "code": "never executed",
                           "data": {"inputs": {}, "decision_time_utc": "2026-10-17T00:00:00Z"}}],
                "edges": [{"from": "start", "to": "gate"}], "credentials": []}
    bundle = tmp_path / "synthetic.zip"
    with ZipFile(bundle, "w") as archive:
        archive.writestr(audit.SOURCE_MEMBER, json.dumps(workflow))
    monkeypatch.setattr(audit, "WORK3_SHA256", sha256(bundle.read_bytes()).hexdigest())
    exported = tmp_path / "export.json"
    exported.write_text(json.dumps(workflow))
    return bundle, exported, workflow


def test_metadata_changes_preserve_static_parity_without_runtime_claim(files):
    bundle, exported, source = files
    workflow = copy.deepcopy(source)
    workflow.update(id="desktop-id", name="desktop", description="", notes=[])
    workflow.pop("version")
    workflow["nodes"].reverse()
    for node in workflow["nodes"]:
        node.update(position={"x": 1, "y": 2}, size={"width": 200, "height": 100})
    exported.write_text(json.dumps(workflow))
    result = audit.audit(bundle, exported)
    assert result["status"] == "PASS_STATIC_EQUIVALENCE_ONLY"
    assert result["source_semantic_sha256"] == result["export_semantic_sha256"]
    assert not any(result[k] for k in ("code_executed", "desktop_execution_verified",
                                     "hosted_execution_verified", "execution_permitted"))
    assert result["formal_gate_promotions"] == result["external_orders"] == 0


@pytest.mark.parametrize("field,value", [("code", "unsafe changed code"), ("data", {"inputs": {"changed": True}})])
def test_code_or_data_changes_fail_static_parity(files, field, value):
    bundle, exported, workflow = files
    workflow["nodes"][1][field] = value
    exported.write_text(json.dumps(workflow))
    assert audit.audit(bundle, exported)["status"] == "FAIL_STATIC_EQUIVALENCE"


@pytest.mark.parametrize("change", ["credential", "order_node", "edge", "schedule", "unknown_node_field", "version"])
def test_unsafe_structure_is_rejected(files, change):
    bundle, exported, workflow = files
    if change == "credential": workflow["credentials"] = [{"id": "forbidden"}]
    if change == "order_node": workflow["nodes"].append({"id": "order", "type": "OrderNode"})
    if change == "edge": workflow["edges"] = []
    if change == "schedule": workflow["schedule"] = "* * * * *"
    if change == "unknown_node_field": workflow["nodes"][1]["parameters"] = {"enabled": True}
    if change == "version": workflow["version"] = "999"
    exported.write_text(json.dumps(workflow))
    with pytest.raises(ValueError): audit.audit(bundle, exported)


def test_wrong_bundle_and_symlink_are_rejected(files, tmp_path):
    bundle, exported, _ = files
    bundle.write_bytes(b"changed")
    with pytest.raises(ValueError, match="PINNED_BUNDLE_HASH"):
        audit.audit(bundle, exported)
    linked = tmp_path / "link"
    linked.symlink_to(bundle)
    with pytest.raises(ValueError, match="REGULAR_FILE"):
        audit.audit(linked, exported)


def test_bool_and_integer_data_are_not_interchangeable(files):
    bundle, exported, workflow = files
    # Python equality regards True == 1; JSON semantic hashes must not.
    workflow["nodes"][1]["data"]["inputs"]["flag"] = True
    with ZipFile(bundle, "w") as archive:
        archive.writestr(audit.SOURCE_MEMBER, json.dumps(workflow))
    old = audit.WORK3_SHA256
    audit.WORK3_SHA256 = sha256(bundle.read_bytes()).hexdigest()
    try:
        workflow["nodes"][1]["data"]["inputs"]["flag"] = 1
        exported.write_text(json.dumps(workflow))
        assert audit.audit(bundle, exported)["status"] == "FAIL_STATIC_EQUIVALENCE"
    finally:
        audit.WORK3_SHA256 = old


def test_cli_does_not_overwrite_existing_receipt(files, tmp_path):
    bundle, exported, _ = files
    out = tmp_path / "receipt.json"
    out.write_text("preserved")
    with pytest.raises(FileExistsError):
        audit.main(["--bundle", str(bundle), "--export", str(exported), "--out", str(out)])
    assert out.read_text() == "preserved"
