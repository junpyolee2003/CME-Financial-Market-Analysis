"""Offline step-2 acceptance; never uses LS network or order calls."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal
from services.trading.bplus.work15.ls_broker_tc_recovery import TCReceiptStore
from services.trading.bplus.work15.ls_tc_position_projection import inspect_execution_link


def fill(order="broker-100", execution="exec-1", qty="1"):
    return SimpleNamespace(body=SimpleNamespace(
        ordr_no=order, is_cd="MNQZ26", ccls_tm="121300001",
        ccls_no=execution, ccls_q=qty, ccls_prc="21000.25"))


class TestTCPositionProjection(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.j = BrokerCommandJournal(Path(self.temp.name)/"commands.sqlite")
        self.tc = TCReceiptStore(self.j)

    def tearDown(self):
        self.j.close()
        self.temp.cleanup()

    def linked(self):
        self.j.stage("client-command-1001", "CIDBT00100", {"test": 1})
        self.j.mark_uncertain("client-command-1001")
        self.j.record_reply("client-command-1001", "broker-100")
        self.tc.capture("TC3", fill())

    def test_unattested_reads_never_promote(self):
        self.linked()
        result = inspect_execution_link(self.j, [{"OvrsFutsExecNo":"exec-1","ExecQty":1}])
        self.assertEqual(result["status"], "BROKER_TC_POSITION_BLOCKED")
        self.assertIn("AUTHORITATIVE_POSITION_MATCH_MISSING", result["reasons"])
        self.assertEqual(result["matched_order_count"], 1)

    def test_orphan_fill_is_blocked(self):
        self.tc.capture("TC3", fill())
        result = inspect_execution_link(self.j, [{"OvrsFutsExecNo":"exec-1","ExecQty":1}], fill_pages_attested=True, positions_attested=True, position_equality_attested=True)
        self.assertIn("ORPHAN_TC_FILL_ORDER", result["reasons"])

    def test_fill_mismatch_and_overfill(self):
        self.linked()
        self.tc.capture("TC3", fill(execution="exec-2"))
        result = inspect_execution_link(self.j, [{"OvrsFutsExecNo":"exec-1","ExecQty":1}], fill_pages_attested=True,positions_attested=True,position_equality_attested=True)
        self.assertIn("BROKER_TC_EXECUTION_MISMATCH", result["reasons"])
        self.assertIn("ORDER_OVERFILL_OR_DUPLICATE_EXECUTION", result["reasons"])

    def test_restart_preserves_projection_and_blocks_orders(self):
        self.linked()
        self.j.close()
        self.j = BrokerCommandJournal(Path(self.temp.name)/"commands.sqlite")
        result = inspect_execution_link(self.j, [{"OvrsFutsExecNo":"exec-1","ExecQty":1}], fill_pages_attested=True,positions_attested=True,position_equality_attested=True)
        self.assertEqual(result["tc_fill_count"], 1)
        self.assertTrue(result["net_position_not_derived_from_tc"])
        self.assertFalse(result["execution_permitted"])
        self.assertIn("JOURNAL_KILL_LATCHED", result["reasons"])

    def test_empty_broker_rows_are_not_authority(self):
        result = inspect_execution_link(self.j, [], fill_pages_attested=False)
        self.assertIn("BROKER_FILL_PAGINATION_UNATTESTED", result["reasons"])
        self.assertIn("AUTHORITATIVE_POSITION_MATCH_MISSING", result["reasons"])


if __name__ == "__main__":
    unittest.main()
