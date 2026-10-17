"""Adversarial no-promotion contract checks for the Work4 seven-gate inventory.

All fixtures are synthetic; no broker, account, network or deployment access.
"""
import json

import pytest

from scripts.work4_evidence_inventory import inspect


BLOCKED = (
    "NQ_CONTRACT_ROLL_SESSION_VERIFIED",
    "MACRO_RELEASE_RECEIPT_VINTAGES_AUDITED",
    "LS_BAR_TIMEZONE_ENDLABEL_ATTESTED",
    "DST_SPECIAL_SESSION_ROLLOVER_VALIDATED",
    "GOLD_AUTHORIZED_READONLY_EXPORT_OR_EXPLICIT_BLOCK",
    "ACTUAL_NEWS_MNQ_REACTION_OR_EXPLICIT_BLOCK",
    "RECOVERY_FENCING_DURABILITY_FAULTS",
)


@pytest.fixture
def fixed_files(tmp_path):
    acceptance = tmp_path / "acceptance.json"
    original = {"checks": {
        **{k: {"status": "BLOCKED_EXTERNAL"} for k in BLOCKED},
        **{f"preexisting_{n}": {"status": "PASS"} for n in range(18)},
    }}
    acceptance.write_text(json.dumps(original), encoding="utf-8")
    identity = tmp_path / "package.json"
    identity.write_text(json.dumps({"sha256": "b" * 64}), encoding="utf-8")
    return acceptance, identity


@pytest.mark.parametrize("claim", [False, True])
def test_desktop_self_attestation_never_implies_verified_import(tmp_path, fixed_files, claim):
    acceptance, identity = fixed_files
    desktop = tmp_path / "desktop.json"
    desktop.write_text(json.dumps({
        "actual_desktop_import_verified": claim,
        "execution_permitted": True,
        "approved_models": 99,
    }), encoding="utf-8")
    original = acceptance.read_bytes()
    result = inspect(acceptance=acceptance, identity=identity, desktop_receipt=desktop)
    assert result["programgarden_desktop"]["real_desktop_import_verified"] is False
    assert result["programgarden_desktop"]["real_desktop_import_claimed"] is claim
    assert result["actual_25_gate_promotions"] == 0
    assert result["accepted_trading_models"] == 0
    assert result["execution_permitted"] is False
    assert acceptance.read_bytes() == original


def test_claimed_full_host_receipt_still_requires_independent_review(tmp_path, fixed_files):
    acceptance, identity = fixed_files
    host = tmp_path / "host.json"
    host.write_text(json.dumps({
        "inventory": {"wsl_ext4_target_available": True},
        "long_soak_24h_pass": True,
        "actual_elapsed_seconds": 86400,
        "status": "OFFLINE_QA_COMPLETED_NOT_G_INT3_APPROVAL",
        "soak": {"long_soak_24h_pass": True},
        "w2_crash_passed": 58,
        "w2_error_passed": 15,
        "w3_passed": 9,
        "execution_permitted": True,
    }), encoding="utf-8")
    result = inspect(acceptance=acceptance, identity=identity, host_receipt=host)
    assert result["wsl2_host"]["reported_ext4_24h"] is True
    assert result["wsl2_host"]["independently_host_reboot_verified"] is False
    assert result["G_INT3"] == "BLOCKED"
    assert result["actual_25_gate_promotions"] == 0
    assert result["execution_permitted"] is False


def test_symlinked_external_evidence_is_rejected(tmp_path, fixed_files):
    acceptance, identity = fixed_files
    real = tmp_path / "real.json"
    real.write_text("{}", encoding="utf-8")
    link = tmp_path / "link.json"
    try:
        link.symlink_to(real)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation unavailable")
    with pytest.raises(ValueError, match="EVIDENCE_SYMLINK_REFUSED"):
        inspect(acceptance=acceptance, identity=identity, desktop_receipt=link)


@pytest.mark.parametrize("file_data", ['[]', '{"checks":{}}', 'not valid json'])
def test_bad_acceptance_inputs_cannot_be_promoted(tmp_path, fixed_files, file_data):
    acceptance, identity = fixed_files
    acceptance.write_text(file_data, encoding="utf-8")
    with pytest.raises((ValueError, json.JSONDecodeError)):
        inspect(acceptance=acceptance, identity=identity)
