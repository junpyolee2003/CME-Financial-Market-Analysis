"""Work15 ProgramGarden control-plane lease: separate from research and broker journals.

A running ProgramGarden workflow must RENEW the short lease; pressing its Stop
button ceases renewals and the Cloud worker is automatically disarmed on expiry.
This is NOT an order release: it cannot rearm the broker's separate kill switch,
cannot call LS SDK, and cannot override signed live-admission proof.
"""
from __future__ import annotations
import secrets
import sqlite3
import threading
import time
from pathlib import Path


class ControlRejected(PermissionError):
    pass


class ProgramGardenControl:
    def __init__(self, path, *, ttl_seconds=45, clock=None):
        if not isinstance(ttl_seconds, int) or not 10 <= ttl_seconds <= 120:
            raise ValueError("CONTROL_TTL_OUT_OF_RANGE")
        self.path = Path(path)
        if self.path.is_symlink():
            raise ControlRejected("CONTROL_DATABASE_SYMLINK")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS control (singleton INTEGER PRIMARY KEY CHECK (singleton=1), generation INTEGER NOT NULL, workflow TEXT NOT NULL, lease_until REAL NOT NULL, stopped INTEGER NOT NULL)")
        self.db.execute("INSERT OR IGNORE INTO control VALUES (1,0,'',0,1)")
        self.lock = threading.RLock()
        self.clock = clock or time.time
        self.ttl = ttl_seconds

    def _row(self):
        return self.db.execute("SELECT generation,workflow,lease_until,stopped FROM control WHERE singleton=1").fetchone()

    def status(self):
        with self.lock:
            generation, workflow, until, stopped = self._row()
            active = not bool(stopped) and self.clock() < until
            return {
                "workflow_active": active,
                "status": "RESEARCH_CONTROL_ACTIVE" if active else "STOPPED_OR_EXPIRED",
                "generation": generation,
                "lease_expires_in_seconds": max(0, int(until - self.clock())) if active else 0,
                "broker_execution_permitted": False,
            }

    def start_or_renew(self, workflow: str, generation: int | None = None):
        if not isinstance(workflow, str) or not 8 <= len(workflow) <= 128 or not all(c.isascii() and (c.isalnum() or c in "-_") for c in workflow):
            raise ControlRejected("WORKFLOW_ID_INVALID")
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                current, owner, until, stopped = self._row()
                live = not stopped and self.clock() < until
                if generation is None:
                    if live:
                        raise ControlRejected("ANOTHER_OR_EXISTING_LEASE_ACTIVE")
                    current += 1
                elif type(generation) is not int or generation != current or not live or workflow != owner:
                    raise ControlRejected("STALE_OR_WRONG_WORKFLOW_LEASE")
                self.db.execute("UPDATE control SET generation=?,workflow=?,lease_until=?,stopped=0 WHERE singleton=1",
                                (current, workflow, self.clock() + self.ttl))
                self.db.execute("COMMIT")
                return self.status()
            except BaseException:
                self.db.execute("ROLLBACK")
                raise

    def stop(self, workflow: str, generation: int):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                current, owner, _, stopped = self._row()
                if type(generation) is not int or current != generation or owner != workflow or stopped:
                    raise ControlRejected("STALE_OR_WRONG_STOP")
                self.db.execute("UPDATE control SET stopped=1,lease_until=0 WHERE singleton=1")
                self.db.execute("COMMIT")
                return self.status()
            except BaseException:
                self.db.execute("ROLLBACK")
                raise

    def close(self):
        self.db.close()
