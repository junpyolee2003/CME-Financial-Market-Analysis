"""Offline, credential-safe readiness snapshot for the eight remaining S0/S1/S3/S4 gates.

No authentication, broker/account requests, orders, database mutations or
filesystem discovery. Only explicitly supplied local file paths are inspected.
A positive readiness result is NOT source/PIT/host acceptance.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys

# Direct python scripts/... invocation must find the project package.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.trading.ls_auth_probe import read_demo_credentials


def _regular(path: Path | None) -> bool:
    if path is None or path.is_symlink():
        return False
    try:
        return stat.S_ISREG(path.stat().st_mode)
    except OSError:
        return False


def _file_status(path: Path | None, purpose: str) -> dict:
    if not _regular(path):
        return {"state": "NOT_ACCESSIBLE_OR_NOT_PROVIDED", "input_sha256": None,
                "bytes": None, "verified_content": False, "purpose": purpose}
    digest = sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return {"state": "LOCAL_FILE_AVAILABLE_UNVERIFIED_CONTENT",
            "input_sha256": digest.hexdigest(), "bytes": path.stat().st_size,
            "verified_content": False, "purpose": purpose}


def inspect(*, env_file: Path, gold_export: Path | None = None,
            ls_archive: Path | None = None, trusted_volume: Path | None = None) -> dict:
    # Never return credentials, variable values, private paths or filenames.
    key, secret = read_demo_credentials(env_file)
    root_ok = bool(trusted_volume and trusted_volume.is_dir() and not trusted_volume.is_symlink())
    result = {
        "version": "work.eight_gate.offline_preflight.v1",
        "network_requests": 0, "account_requests": 0, "orders": 0,
        "ls_demo_marketdata": {
            "state": "LOCAL_DEMO_KEYS_PRESENT_NOT_PROBED" if key and secret
                     else "MISSING_LOCAL_DEMO_KEYS",
            "requires_readonly_probe": True, "nq_entitlement_verified": False,
            "mnq_entitlement_verified": False,
            "bar_label_attested": False,
        },
        "existing_ls_archive": _file_status(ls_archive, "READ_ONLY_RESEARCH_ARCHIVE"),
        "gold_news_export": _file_status(gold_export, "AUTHORIZED_READ_ONLY_NEWS_EXPORT"),
        "programgarden_host": {
            "state": "TARGET_PATH_EXISTS_UNVERIFIED" if root_ok else "TARGET_PATH_NOT_ACCESSIBLE",
            "independent_persistent_volume_verified": False,
            "windows_wsl2_fsync_recovery_verified": False,
            "twenty_four_hour_soak_verified": False,
            "G_INT3": "BLOCKED",
        },
        "next_stage_sequence": ["S0", "S1", "S3", "S4"],
        "S2_retrain_required": False,
        "execution_permitted": False,
    }
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--gold-export", type=Path)
    parser.add_argument("--ls-archive", type=Path)
    parser.add_argument("--trusted-volume", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    a = parser.parse_args(argv)
    result = inspect(env_file=a.env_file, gold_export=a.gold_export,
                     ls_archive=a.ls_archive, trusted_volume=a.trusted_volume)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    # No local path, API key, token, headline or article body is printed.
    print(json.dumps({"state": result["ls_demo_marketdata"]["state"],
                      "news": result["gold_news_export"]["state"],
                      "volume": result["programgarden_host"]["state"],
                      "output_written": True, "execution_permitted": False}))


if __name__ == "__main__":
    main()
