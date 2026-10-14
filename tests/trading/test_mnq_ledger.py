import pytest
from services.trading.ledger import OrderLedger


def test_idempotency_blocks_duplicates_and_unresolved_intents(tmp_path):
    file = tmp_path / "orders.sqlite3"
    ledger = OrderLedger(file)
    assert ledger.prepare("20261015-MNQ-1", "MNQZ26", "LONG", 1)
    assert not ledger.prepare("20261015-MNQ-1", "MNQZ26", "LONG", 1)
    assert not OrderLedger(file).prepare("20261015-MNQ-2", "MNQZ26", "SHORT", 1)
    assert ledger.outstanding() == [("20261015-MNQ-1", "PREPARED")]
    ledger.transition("20261015-MNQ-1", "UNKNOWN")
    assert not ledger.prepare("20261015-MNQ-2", "MNQZ26", "SHORT", 1)
    ledger.transition("20261015-MNQ-1", "REJECTED")
    assert ledger.prepare("20261015-MNQ-2", "MNQZ26", "SHORT", 1)


def test_no_terminal_resurrection_or_account_type_mixing(tmp_path):
    ledger = OrderLedger(tmp_path / "orders.sqlite3")
    with pytest.raises(ValueError):
        ledger.prepare("id", "NQZ26", "LONG", 1)
    with pytest.raises(ValueError):
        ledger.prepare("id", "MNQZ26", "LONG", 2)
    assert ledger.prepare("id", "MNQZ26", "LONG", 1)
    ledger.transition("id", "SENT", "broker-1")
    ledger.transition("id", "ACKNOWLEDGED", "broker-1")
    with pytest.raises(ValueError):
        ledger.transition("id", "FILLED", "broker-2")
    ledger.transition("id", "FILLED", "broker-1")
    with pytest.raises(ValueError):
        ledger.transition("id", "SENT")
    assert ledger.outstanding() == []
