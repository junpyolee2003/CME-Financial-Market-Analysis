"""Read-only Work4 evidence inventory for the 7 unfinished S0-S4 gates.

No network/accounts/keys/Telegram sessions, no orders, no promotion to PASS.
Only explicitly supplied local files are opened. The 25 acceptance ledger is
NEVER modified. Report contains hashes/counts/states but no article content.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import stat
from zipfile import ZipFile

# Allow direct invocation as: python scripts/work4_evidence_inventory.py
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

MAX_JSON = 16 * 1024 * 1024
MAX_NEWS = 64 * 1024 * 1024
HEX64 = re.compile(r"^[0-9a-f]{64}$")
EXPECTED = (
    "NQ_CONTRACT_ROLL_SESSION_VERIFIED",
    "MACRO_RELEASE_RECEIPT_VINTAGES_AUDITED",
    "LS_BAR_TIMEZONE_ENDLABEL_ATTESTED",
    "DST_SPECIAL_SESSION_ROLLOVER_VALIDATED",
    "GOLD_AUTHORIZED_READONLY_EXPORT_OR_EXPLICIT_BLOCK",
    "ACTUAL_NEWS_MNQ_REACTION_OR_EXPLICIT_BLOCK",
    "RECOVERY_FENCING_DURABILITY_FAULTS",
)


def _file(path: Path | None, max_size: int) -> bytes | None:
    if path is None:
        return None
    path = Path(path)
    if path.is_symlink():
        raise ValueError("EVIDENCE_SYMLINK_REFUSED")
    size = path.stat().st_size if path.is_file() else -1
    if not 0 <= size <= max_size or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("BOUNDED_REGULAR_EVIDENCE_FILE_REQUIRED")
    return path.read_bytes()


def _json(path: Path | None, max_size=MAX_JSON):
    raw = _file(path, max_size)
    if raw is None:
        return None, None
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("RECEIPT_JSON_OBJECT_REQUIRED")
    return data, sha256(raw).hexdigest()


def inspect(*, acceptance: Path, identity: Path,
            bundle: Path | None = None, gold_export: Path | None = None,
            host_receipt: Path | None = None,
            desktop_receipt: Path | None = None):
    ledger, led_sha = _json(acceptance)
    manifest, id_sha = _json(identity)
    if ledger is None or manifest is None:
        raise ValueError("COMMITTED_BASELINE_AND_PACKAGE_IDENTITY_REQUIRED")
    checks = ledger.get("checks", {})
    if not isinstance(checks, dict) or any(k not in checks for k in EXPECTED):
        raise ValueError("FIXED_25_GATE_LEDGER_REQUIRED")
    if sum(c.get("status") == "PASS" for c in checks.values()) != 18 or len(checks) != 25:
        raise ValueError("WORK3_18_OF_25_BASELINE_REQUIRED")
    if not isinstance(manifest.get("sha256"), str) or not HEX64.fullmatch(manifest["sha256"]):
        raise ValueError("WORK3_PACKAGE_HASH_REQUIRED")

    zip_value = {"state": "NOT_PROVIDED", "sha256_matches_work3": False}
    zipped = _file(bundle, 512 * 1024 * 1024)
    if zipped is not None:
        import io
        checksum = sha256(zipped).hexdigest()
        with ZipFile(io.BytesIO(zipped)) as z:
            names = z.namelist()
            # Never extract potentially unsafe archives or follow links.
            if not names or len(names) > 2000 or len(set(names)) != len(names):
                raise ValueError("ZIP_FILE_LIST_INVALID")
            if any(n.startswith("/") or "\\" in n or ".." in Path(n).parts for n in names):
                raise ValueError("ZIP_PATH_TRAVERSAL")
            if sum(i.file_size for i in z.infolist()) > 800 * 1024 * 1024:
                raise ValueError("ZIP_UNCOMPRESSED_BYTES_EXCEEDED")
            count = len(names)
        zip_value = {"state": "PRESENT_HASH_CHECKED",
                     "bytes": len(zipped), "file_entries": count,
                     "sha256": checksum,
                     "sha256_matches_work3": checksum == manifest["sha256"]}

    gold = {"state": "NOT_PROVIDED", "accepted_news_rows": 0,
            "original_news_first_receipt_attested": False}
    raw = _file(gold_export, MAX_NEWS)
    if raw is not None:
        # These are metadata rows, not a login/account session nor article bodies.
        from services.trading.bplus.news_bridge.gold import GoldArchive
        rows = []
        for line in raw.splitlines():
            if len(rows) >= 200000 or len(line) > 256 * 1024:
                raise ValueError("BOUNDED_NEWS_EXPORT_REQUIRED")
            if line.strip():
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("NEWS_OBJECT_REQUIRED")
                rows.append(row)
        archive = GoldArchive(rows)
        gold = {"state": "METADATA_VALIDATED_NO_FIRST_RECEIPT_ATTESTATION"
                      if not archive.rejected else "QUARANTINED_EXPORT",
                "sha256": sha256(raw).hexdigest(),
                "input_rows": len(rows), "accepted_news_rows": len(archive.rows),
                "rejected_news_rows": len(archive.rejected),
                "original_news_first_receipt_attested": False,
                "news_revision_chain_verified": False}
    host_data, host_sha = _json(host_receipt)
    host = {"state": "NOT_PROVIDED", "reported_ext4_24h": False,
            "independently_host_reboot_verified": False}
    if host_data is not None:
        inv = host_data.get("inventory")
        eligible = (isinstance(inv, dict) and inv.get("wsl_ext4_target_available") is True)
        soak = host_data.get("soak")
        elapsed = host_data.get("actual_elapsed_seconds")
        reported = (eligible and host_data.get("long_soak_24h_pass") is True and
                    host_data.get("status") == "OFFLINE_QA_COMPLETED_NOT_G_INT3_APPROVAL" and
                    isinstance(elapsed, (int, float)) and elapsed >= 86400 and
                    isinstance(soak, dict) and soak.get("long_soak_24h_pass") is True and
                    all(host_data.get(k) == v for k,v in
                        (("w2_crash_passed", 58), ("w2_error_passed", 15), ("w3_passed", 9))))
        host = {"state": "HOST_REPORT_PRESENT_REQUIRES_DEVICE_REVIEW",
                "sha256": host_sha, "reported_ext4_24h": bool(reported),
                "independently_host_reboot_verified": False,
                "execution_permitted": False}
    desktop_data, desktop_sha = _json(desktop_receipt)
    desktop = {"state": "NOT_PROVIDED", "real_desktop_import_verified": False}
    if desktop_data is not None:
        desktop = {
            "state": "DESKTOP_RECEIPT_SUBMITTED_UNVERIFIED",
            "sha256": desktop_sha,
            "real_desktop_import_claimed": desktop_data.get("actual_desktop_import_verified") is True,
            "real_desktop_import_verified": False,
            "execution_permitted": False,
        }
    return {
        "version": "work4.seven_gate.local.inventory.v1",
        "baseline_acceptance_sha256": led_sha,
        "work3_package_identity_sha256": id_sha,
        "fixed_acceptance": {"passing": 18, "required": 25, "unchanged": True},
        "remaining_gate_ids": list(EXPECTED),
        "work3_bundle": zip_value,
        "gold_metadata": gold,
        "wsl2_host": host,
        "programgarden_desktop": desktop,
        "actual_25_gate_promotions": 0,
        "accepted_trading_models": 0, "accepted_trading_strategies": 0,
        "G_INT3": "BLOCKED", "execution_permitted": False,
        "network_requests": 0, "account_requests": 0, "orders": 0,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--acceptance", type=Path,
        default=Path("docs/competition2026/s04/acceptance_results.json"))
    p.add_argument("--identity", type=Path,
        default=Path("docs/competition2026/work3/package_identity.json"))
    p.add_argument("--bundle", type=Path)
    p.add_argument("--gold-export", type=Path)
    p.add_argument("--host-receipt", type=Path)
    p.add_argument("--desktop-receipt", type=Path)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    result = inspect(acceptance=a.acceptance, identity=a.identity, bundle=a.bundle,
                     gold_export=a.gold_export, host_receipt=a.host_receipt,
                     desktop_receipt=a.desktop_receipt)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(a.out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as target:
        json.dump(result, target, indent=2, sort_keys=True)
        target.write("\n")
        target.flush()
        os.fsync(target.fileno())
    print(json.dumps({"status": "EVIDENCE_INVENTORY_NOT_AUTOMATIC_ACCEPTANCE",
                      "pass": 18, "required": 25,
                      "gold_rows": result["gold_metadata"]["accepted_news_rows"],
                      "host_reported_24h": result["wsl2_host"]["reported_ext4_24h"],
                      "execution_permitted": False}))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
