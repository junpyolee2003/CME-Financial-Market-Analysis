"""Durable idempotent *dry-run* order intent log; not an order router.

UNKNOWN/SENT/ACKNOWLEDGED states must be reconciled against the broker before
new orders can be contemplated. The database never infers a fill from a timeout.
"""
from __future__ import annotations

from contextlib import closing

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Literal

TERMINAL = {"FILLED", "REJECTED", "CANCELED"}
ALLOWED = {
    "PREPARED": {"SENT", "CANCELED", "UNKNOWN"},
    "SENT": {"ACKNOWLEDGED", "FILLED", "REJECTED", "CANCELED", "UNKNOWN"},
    "ACKNOWLEDGED": {"FILLED", "REJECTED", "CANCELED", "UNKNOWN"},
    "UNKNOWN": {"ACKNOWLEDGED", "FILLED", "REJECTED", "CANCELED"},
    "FILLED": set(), "REJECTED": set(), "CANCELED": set(),
}


class OrderLedger:
    def __init__(self, database_path: str | Path):
        self.path = str(database_path)
        with closing(self._connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS order_intents (
                signal_id TEXT PRIMARY KEY, contract TEXT NOT NULL,
                side TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity > 0),
                status TEXT NOT NULL, broker_order_id TEXT,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )""")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.execute("PRAGMA busy_timeout = 10000")
        return db

    def status(self, signal_id: str) -> str | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT status FROM order_intents WHERE signal_id=?", (signal_id,)).fetchone()
            return row[0] if row else None

    def outstanding(self) -> list[tuple[str, str]]:
        with closing(self._connect()) as db:
            return list(db.execute("SELECT signal_id, status FROM order_intents WHERE status NOT IN ('FILLED','REJECTED','CANCELED')"))

    def prepare(self, signal_id: str, contract: str, side: Literal["LONG", "SHORT"], quantity: int) -> bool:
        """Atomic single-intent reservation. Do not create if *any* unresolved intent."""
        if not signal_id or not contract.startswith("MNQ") or side not in ("LONG", "SHORT") or quantity != 1:
            raise ValueError("INVALID_MNQ_DRY_RUN_INTENT")
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                if db.execute("SELECT 1 FROM order_intents WHERE signal_id=?", (signal_id,)).fetchone():
                    db.execute("COMMIT")
                    return False
                if db.execute("SELECT 1 FROM order_intents WHERE status NOT IN ('FILLED','REJECTED','CANCELED') LIMIT 1").fetchone():
                    db.execute("COMMIT")
                    return False
                db.execute("INSERT INTO order_intents VALUES (?,?,?,?,?,?,?,?)",
                           (signal_id, contract, side, quantity, "PREPARED", None, now, now))
                db.execute("COMMIT")
                return True
            except Exception:
                db.execute("ROLLBACK")
                raise

    def transition(self, signal_id: str, status: str, broker_order_id: str | None = None) -> None:
        if status not in ALLOWED:
            raise ValueError("INVALID_ORDER_STATUS")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute("SELECT status, broker_order_id FROM order_intents WHERE signal_id=?", (signal_id,)).fetchone()
                if row is None or status not in ALLOWED[row[0]]:
                    raise ValueError("INVALID_ORDER_TRANSITION")
                if row[1] and broker_order_id and row[1] != broker_order_id:
                    raise ValueError("BROKER_ORDER_ID_MISMATCH")
                db.execute("UPDATE order_intents SET status=?,broker_order_id=?,updated_at=? WHERE signal_id=?",
                           (status, row[1] or broker_order_id, datetime.now(timezone.utc).isoformat(), signal_id))
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise

