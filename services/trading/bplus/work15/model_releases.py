"""Operator-managed immutable model releases; no broker or workflow writes.

Use an existing trusted artifact directory. A release selects its pinned
manifest and case; it does not install Python/joblib files from ProgramGarden.
Activation and rollback only change an atomic registry pointer. The running
AI service validates the selected model before replacing its in-memory model.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import sqlite3


class ReleaseBlocked(ValueError):
    pass


@dataclass(frozen=True)
class ModelRelease:
    release_id: str
    assets: Path
    manifest_sha256: str
    case_id: str
    source_commit: str


def manifest_hash(assets):
    return hashlib.sha256((Path(assets)/"manifest.json").read_bytes()).hexdigest()


class ModelReleaseRegistry:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS release (
                    id TEXT PRIMARY KEY, assets TEXT NOT NULL,
                    manifest_sha TEXT NOT NULL, case_id TEXT NOT NULL,
                    source_commit TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS active (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    id TEXT NOT NULL, generation INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS history (
                    seq INTEGER PRIMARY KEY, previous_id TEXT, next_id TEXT NOT NULL,
                    changed_at TEXT NOT NULL, generation INTEGER NOT NULL);
            """)
        os.chmod(self.path, 0o600)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
            yield db
        finally:
            db.close()

    def register(self, *, release_id, assets, expected_manifest_sha256,
                 case_id, source_commit):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", release_id):
            raise ReleaseBlocked("RELEASE_ID_INVALID")
        if not re.fullmatch(r"[0-9a-f]{40}", source_commit):
            raise ReleaseBlocked("FULL_SOURCE_COMMIT_REQUIRED")
        if not re.fullmatch(r"[0-9a-f]{64}", expected_manifest_sha256):
            raise ReleaseBlocked("EXPECTED_MANIFEST_HASH_REQUIRED")
        root = Path(assets).resolve(strict=True)
        if manifest_hash(root) != expected_manifest_sha256:
            raise ReleaseBlocked("RELEASE_MANIFEST_HASH_MISMATCH")
        cases = json.loads((root/"cases.json").read_text())
        if not isinstance(cases, list) or case_id not in {c["id"] for c in cases}:
            raise ReleaseBlocked("RELEASE_CASE_MISSING")
        row = (release_id, str(root), expected_manifest_sha256, case_id, source_commit)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                old = db.execute("SELECT * FROM release WHERE id=?", (release_id,)).fetchone()
                if old is not None and old != row:
                    raise ReleaseBlocked("IMMUTABLE_RELEASE_CONFLICT")
                db.execute("INSERT OR IGNORE INTO release VALUES(?,?,?,?,?)", row)
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise

    @staticmethod
    def _reference(row):
        if row is None:
            raise ReleaseBlocked("RELEASE_NOT_REGISTERED")
        ref = ModelRelease(row[0], Path(row[1]), row[2], row[3], row[4])
        if manifest_hash(ref.assets) != ref.manifest_sha256:
            raise ReleaseBlocked("REGISTERED_ARTIFACTS_CHANGED")
        return ref

    def current(self):
        with self.connection() as db:
            row = db.execute("SELECT r.* FROM release r JOIN active a ON a.id=r.id WHERE a.singleton=1").fetchone()
        return None if row is None else self._reference(row)

    def activate(self, release_id, *, expected_current, rollback=False):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                active = db.execute("SELECT id,generation FROM active WHERE singleton=1").fetchone()
                current, generation = active if active else (None, 0)
                if current != expected_current:
                    raise ReleaseBlocked("ACTIVE_RELEASE_CHANGED")
                if rollback:
                    prev = db.execute("SELECT previous_id FROM history ORDER BY seq DESC LIMIT 1").fetchone()
                    if not prev or prev[0] is None:
                        raise ReleaseBlocked("NO_PREVIOUS_REGISTERED_RELEASE")
                    release_id = prev[0]
                ref = self._reference(db.execute("SELECT * FROM release WHERE id=?", (release_id,)).fetchone())
                if release_id == current:
                    db.execute("COMMIT")
                    return ref
                generation += 1
                db.execute("INSERT OR REPLACE INTO active VALUES(1,?,?)", (release_id, generation))
                db.execute("INSERT INTO history(previous_id,next_id,changed_at,generation) VALUES(?,?,?,?)",
                    (current, release_id, datetime.now(timezone.utc).isoformat(), generation))
                db.execute("COMMIT")
                return ref
            except Exception:
                db.execute("ROLLBACK")
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True)
    actions = parser.add_subparsers(dest="action", required=True)
    register = actions.add_parser("register")
    for name in ("release-id", "assets", "manifest-sha256", "case-id", "source-commit"):
        register.add_argument("--"+name, required=True)
    activate = actions.add_parser("activate")
    activate.add_argument("--release-id", required=True)
    activate.add_argument("--expected-current", required=True)
    rollback = actions.add_parser("rollback")
    rollback.add_argument("--expected-current", required=True)
    actions.add_parser("status")
    args = parser.parse_args()
    catalog = ModelReleaseRegistry(args.registry)
    if args.action == "register":
        catalog.register(release_id=args.release_id, assets=args.assets,
            expected_manifest_sha256=args.manifest_sha256, case_id=args.case_id,
            source_commit=args.source_commit)
    elif args.action in ("activate", "rollback"):
        catalog.activate(getattr(args, "release_id", None),
            expected_current=None if args.expected_current == "NONE" else args.expected_current,
            rollback=args.action == "rollback")
    ref = catalog.current()
    print(json.dumps({"active_release": ref.release_id if ref else None,
        "manifest_sha256": ref.manifest_sha256 if ref else None,
        "case_id": ref.case_id if ref else None, "orders_sent": 0}))


if __name__ == "__main__":
    main()
