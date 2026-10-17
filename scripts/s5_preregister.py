"""Freeze a no-trade S5 forward-evaluation policy BEFORE collecting new bars.

Saves only provenance hashes of the selected artifacts, not their contents.
Requires a *pre-existing* JSON list of already-exposed bar identities. A sealed
file is auditable evidence of stated local intent, not independent notarization.
Never supplies broker credentials, requests market data or approves orders.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess

from services.trading.bplus.quant.s5_evidence import canonical_hash


def artifact_sha256(file_path):
    path = Path(file_path)
    if not path.is_file() or path.is_symlink():
        raise ValueError("S5_REGULAR_ARTIFACT_FILE_REQUIRED")
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    if not size:
        raise ValueError("S5_NONEMPTY_ARTIFACT_REQUIRED")
    return digest.hexdigest()


def build_policy(model, features, risk, strategy, protocol, exposure_index, *, source_commit, now):
    ids = json.loads(Path(exposure_index).read_text(encoding="utf-8"))
    if not isinstance(ids, list) or not ids or not all(isinstance(x, str) and x for x in ids):
        raise ValueError("S5_NONEMPTY_EXPOSURE_ID_LIST_REQUIRED")
    if len(set(ids)) != len(ids):
        raise ValueError("S5_DUPLICATE_HISTORICAL_EXPOSURE_ID")
    policy = {
        "version": "s5.preregistration.v1",
        "source_commit": source_commit,
        "model_sha256": artifact_sha256(model),
        "features_sha256": artifact_sha256(features),
        "risk_sha256": artifact_sha256(risk),
        "strategy_sha256": artifact_sha256(strategy),
        "evaluation_protocol_sha256": artifact_sha256(protocol),
        "exposure_index_sha256": canonical_hash(sorted(ids)),
        "exposure_index_count": len(ids),
        "frozen_at_utc": now.isoformat().replace("+00:00", "Z"),
        "approved_models": 0,
        "execution_permitted": False,
        "claims_independent_notarization": False,
        "claims_external_source_attestation": False,
    }
    return policy


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    for field in ("model", "features", "risk", "strategy", "protocol", "exposure-index", "out"):
        ap.add_argument("--" + field, required=True)
    args = ap.parse_args(argv)
    source_commit = subprocess.run(
        ["git", "rev-parse", "--verify", "HEAD"], check=True,
        stdout=subprocess.PIPE, text=True).stdout.strip()
    policy = build_policy(
        args.model, args.features, args.risk, args.strategy, args.protocol,
        args.exposure_index, source_commit=source_commit,
        now=datetime.now(timezone.utc))
    path = Path(args.out)
    payload = (json.dumps(policy, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    # Exclusive and permission-limited: no silent changes to an existing seal.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
    except Exception:
        # This failed attempt must never be treated as a completed freeze.
        raise
    print(json.dumps({"version": policy["version"], "policy_sha256": canonical_hash(policy),
                      "exposure_index_count": policy["exposure_index_count"],
                      "external_attestation_verified": False,
                      "execution_permitted": False,
                      "output": str(path)}, sort_keys=True))


if __name__ == "__main__":
    main()
