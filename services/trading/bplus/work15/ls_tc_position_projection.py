"""Work15 step 2: durable TC-to-command correlation and broker fill comparison.

Read-only projection over the EXISTING protected SQLite command journal and TC
receipt table. It never derives a net position from executions without an
authoritative broker position snapshot or an attested buy/sell mapping.
No SDK requests, account changes, order transmissions, or frozen ledger writes.
"""
from __future__ import annotations
from collections import Counter
from collections.abc import Mapping
from .ls_broker_tc_recovery import TCReceiptStore


class BrokerProjectionBlocked(ValueError):
    pass


def _safe_rows(value):
    if not isinstance(value, list):
        raise BrokerProjectionBlocked("BROKER_FILLS_NOT_LIST")
    result = {}
    for row in value:
        if hasattr(row, "model_dump"):
            row = row.model_dump(mode="python")
        if not isinstance(row, Mapping):
            raise BrokerProjectionBlocked("BROKER_FILL_ROW_INVALID")
        number = str(row.get("OvrsFutsExecNo", "") or "").strip()
        try:
            quantity = int(row.get("ExecQty", -1))
        except (ValueError, TypeError):
            raise BrokerProjectionBlocked("BROKER_FILL_QTY_INVALID") from None
        if not number or quantity <= 0 or number in result:
            raise BrokerProjectionBlocked("BROKER_FILL_DUPLICATE_OR_INVALID")
        result[number] = quantity
    return result


def inspect_execution_link(journal, broker_fill_rows=None, *,
                           fill_pages_attested=False,
                           positions_attested=False,
                           position_equality_attested=False):
    """Compare persisted TC3 fills to locally ACKed orders and broker fills.

    'MATCHED_BUT_POSITION_UNATTESTED' is intentionally NOT a go-live signal.
    An empty broker response cannot prove flat positions. Missing authoritative
    paginated reads never promote a healthy-looking event stream.
    """
    TCReceiptStore(journal)  # Only idempotent schema availability.
    commands = list(journal.db.execute(
        "SELECT id, tr, state, broker_id FROM command"
    ))
    receipts = list(journal.db.execute(
        "SELECT order_no,contract,fill_no,fill_qty FROM work15_tc_receipts WHERE channel='TC3'"
    ))
    reasons = []
    by_order = {}
    for client, tr, state, broker in commands:
        if broker:
            if broker in by_order and by_order[broker] != client:
                reasons.append("BROKER_ORDER_ID_COLLISION")
            by_order[broker] = client
        if state == "UNKNOWN_RECONCILE_REQUIRED":
            reasons.append("UNKNOWN_REMOTE_ORDER_OUTCOME")
    unique = {}
    for broker, contract, fill_no, quantity in receipts:
        if broker not in by_order:
            reasons.append("ORPHAN_TC_FILL_ORDER")
        if not fill_no or fill_no in unique:
            reasons.append("DUPLICATE_TC_EXECUTION_ID")
        if not isinstance(quantity, int) or quantity <= 0:
            reasons.append("INVALID_TC_FILL_QUANTITY")
        unique[fill_no] = (broker, contract, quantity)
    qty_by_order = Counter()
    for broker, _, _, qty in receipts:
        qty_by_order[broker] += qty
    # Work15 SDK admission currently caps each new order at one contract.
    # Executions beyond one contract must stop even if broker rows agree.
    for broker, qty in qty_by_order.items():
        if qty > 1:
            reasons.append("ORDER_OVERFILL_OR_DUPLICATE_EXECUTION")
    if fill_pages_attested is not True:
        reasons.append("BROKER_FILL_PAGINATION_UNATTESTED")
    if broker_fill_rows is None:
        reasons.append("BROKER_FILL_SNAPSHOT_MISSING")
    else:
        try:
            remote = _safe_rows(broker_fill_rows)
            if {k: v[2] for k, v in unique.items()} != remote:
                reasons.append("BROKER_TC_EXECUTION_MISMATCH")
        except BrokerProjectionBlocked as exc:
            reasons.append(str(exc))
    if positions_attested is not True or position_equality_attested is not True:
        reasons.append("AUTHORITATIVE_POSITION_MATCH_MISSING")
    if journal.state()["kill"]:
        reasons.append("JOURNAL_KILL_LATCHED")
    reasons = sorted(set(reasons))
    return {
        "status": "BROKER_TC_POSITION_RECONCILED" if not reasons else "BROKER_TC_POSITION_BLOCKED",
        "reasons": reasons,
        "command_count": len(commands),
        "tc_fill_count": len(receipts),
        "matched_order_count": len({b for b, _, _, _ in receipts if b in by_order}),
        "fill_quantity_total": sum(q for _, _, _, q in receipts),
        "net_position_not_derived_from_tc": True,
        "execution_permitted": False,
    }
