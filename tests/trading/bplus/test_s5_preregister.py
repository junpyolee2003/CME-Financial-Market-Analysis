"""Offline-only S5 preregistration fixtures. No order transport."""
import json
from datetime import datetime, timezone
import pytest

from scripts.s5_preregister import artifact_sha256, build_policy
from services.trading.bplus.quant.s5_evidence import evaluate_forward_capture, canonical_hash


def files(tmp_path):
    paths = []
    for name in ("model", "features", "risk", "strategy", "protocol"):
        p = tmp_path / (name + ".json")
        p.write_text('{"version":"synthetic-test"}', encoding="utf-8")
        paths.append(p)
    exposure = tmp_path / "exposures.json"
    exposure.write_text(json.dumps(["old-frozen-MNQ-bar-1", "old-frozen-MNQ-bar-2"]))
    return paths, exposure


def test_policy_contains_byte_level_artifact_hash_and_exposure_digest(tmp_path):
    paths, index = files(tmp_path)
    now = datetime(2026, 10, 17, tzinfo=timezone.utc)
    p = build_policy(*paths, index, source_commit="1"*40, now=now)
    assert p["exposure_index_sha256"] == canonical_hash(["old-frozen-MNQ-bar-1", "old-frozen-MNQ-bar-2"])
    assert p["exposure_index_count"] == 2
    assert not p["claims_independent_notarization"]
    assert not p["execution_permitted"]
    assert all(p[x+"_sha256"] == artifact_sha256(paths[i])
               for i, x in enumerate(("model", "features", "risk", "strategy", "evaluation_protocol")))


def test_artifact_revision_changes_freeze_hash(tmp_path):
    paths, index = files(tmp_path)
    now = datetime(2026, 10, 17, tzinfo=timezone.utc)
    old = build_policy(*paths, index, source_commit="1"*40, now=now)
    paths[0].write_text('{"version":"revised"}', encoding="utf-8")
    new = build_policy(*paths, index, source_commit="1"*40, now=now)
    assert canonical_hash(old) != canonical_hash(new)


def test_exposure_revision_changes_freeze_hash(tmp_path):
    paths, index = files(tmp_path)
    now = datetime(2026, 10, 17, tzinfo=timezone.utc)
    old = build_policy(*paths, index, source_commit="1"*40, now=now)
    index.write_text(json.dumps(["new-old-bar"]))
    new = build_policy(*paths, index, source_commit="1"*40, now=now)
    assert canonical_hash(old) != canonical_hash(new)


@pytest.mark.parametrize("values", [[], ["duplicate", "duplicate"], ["valid", ""], "not-a-list"])
def test_incomplete_exposure_index_fails(tmp_path, values):
    paths, index = files(tmp_path)
    index.write_text(json.dumps(values))
    with pytest.raises(ValueError, match="S5_"):
        build_policy(*paths, index, source_commit="1"*40,
                     now=datetime(2026, 10, 17, tzinfo=timezone.utc))


def test_missing_zero_or_symlink_artifact_fails_closed(tmp_path):
    paths, index = files(tmp_path)
    paths[0].unlink()
    with pytest.raises(ValueError, match="S5_REGULAR_ARTIFACT_FILE_REQUIRED"):
        build_policy(*paths, index, source_commit="1"*40, now=datetime.now(timezone.utc))
    paths[0].write_bytes(b"")
    with pytest.raises(ValueError, match="S5_NONEMPTY_ARTIFACT_REQUIRED"):
        build_policy(*paths, index, source_commit="1"*40, now=datetime.now(timezone.utc))
    paths[0].unlink()
    paths[0].symlink_to(paths[1])
    with pytest.raises(ValueError, match="S5_REGULAR_ARTIFACT_FILE_REQUIRED"):
        build_policy(*paths, index, source_commit="1"*40, now=datetime.now(timezone.utc))
