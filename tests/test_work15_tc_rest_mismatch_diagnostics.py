import sqlite3
import unittest
from services.trading.bplus.work15.ls_broker_tc_recovery import TCReceiptStore


class ReconcileDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("""CREATE TABLE work15_tc_receipts (
            event_key TEXT PRIMARY KEY, digest TEXT, channel TEXT, order_no TEXT,
            contract TEXT, fill_no TEXT, fill_qty INTEGER, event_time TEXT)""")
        self.store = TCReceiptStore.__new__(TCReceiptStore)
        self.store.db = self.db

    def tearDown(self):
        self.db.close()

    def tc(self, number, qty):
        self.db.execute(
            "INSERT INTO work15_tc_receipts VALUES (?,?,?,?,?,?,?,?)",
            (number, "digest", "TC3", "1234", "MNQZ26", number, qty, "123456"))

    def rest(self, number, qty):
        return {"OvrsFutsExecNo": number, "ExecQty": qty}

    def test_same_ids_and_qty_agree_without_permissions(self):
        self.tc("A", 1)
        result = self.store.reconcile_fill_ids([self.rest("A", 1)], broker_read_verified=True)
        self.assertEqual(result["status"], "TC_BROKER_FILLS_AGREE_RESEARCH_ONLY")
        self.assertFalse(result["execution_permitted"])

    def test_different_execution_ids_remain_blocked_with_counts(self):
        self.tc("TC-A", 1)
        result = self.store.reconcile_fill_ids([self.rest("REST-B", 1)], broker_read_verified=True)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["tc_only_execution_count"], 1)
        self.assertEqual(result["rest_only_execution_count"], 1)
        self.assertEqual(result["quantity_mismatch_count"], 0)
        self.assertNotIn("TC-A", repr(result))
        self.assertNotIn("REST-B", repr(result))
        self.assertFalse(result["execution_permitted"])

    def test_same_id_different_qty_remains_blocked(self):
        self.tc("A", 1)
        result = self.store.reconcile_fill_ids([self.rest("A", 2)], broker_read_verified=True)
        self.assertEqual(result["quantity_mismatch_count"], 1)
        self.assertEqual(result["tc_only_execution_count"], 0)
        self.assertEqual(result["rest_only_execution_count"], 0)
        self.assertEqual(result["tc_total_quantity"], 1)
        self.assertEqual(result["rest_total_quantity"], 2)

    def test_different_fill_id_namespace_unique_orders_agree_research_only(self):
        self.tc("1234567890", 1)
        self.db.execute("UPDATE work15_tc_receipts SET order_no='1266'")
        result = self.store.reconcile_fill_ids(
            [{"OvrsFutsExecNo":"2011","ExecQty":1,
              "OvrsFutsOrdNo":"1266","IsuCodeVal":"MNQZ26"}],
            broker_read_verified=True)
        self.assertEqual(result["status"], "TC_BROKER_FILLS_AGREE_RESEARCH_ONLY")
        self.assertEqual(result["match_method"], "UNIQUE_CONTRACT_ORDER_QTY")
        self.assertFalse(result["execution_permitted"])

    def test_duplicate_partials_same_order_remain_blocked(self):
        self.tc("1234567890", 1)
        self.tc("1234567891", 1)
        self.db.execute("UPDATE work15_tc_receipts SET order_no='1266'")
        result = self.store.reconcile_fill_ids(
            [{"OvrsFutsExecNo":"2001","ExecQty":1,
              "OvrsFutsOrdNo":"1266","IsuCodeVal":"MNQZ26"},
             {"OvrsFutsExecNo":"2002","ExecQty":1,
              "OvrsFutsOrdNo":"1266","IsuCodeVal":"MNQZ26"}],
            broker_read_verified=True)
        self.assertEqual(result["status"], "BLOCKED")

    def test_different_contract_or_quantity_remains_blocked(self):
        self.tc("1234567890", 1)
        self.db.execute("UPDATE work15_tc_receipts SET order_no='1266'")
        for contract,qty in [("MESZ26",1),("MNQZ26",2)]:
            result = self.store.reconcile_fill_ids(
                [{"OvrsFutsExecNo":"2001","ExecQty":qty,
                  "OvrsFutsOrdNo":"1266","IsuCodeVal":contract}],
                broker_read_verified=True)
            self.assertEqual(result["status"], "BLOCKED")

    def test_unverified_broker_read_remains_blocked(self):
        self.assertEqual(
            self.store.reconcile_fill_ids([], broker_read_verified=False)["status"],
            "BLOCKED")


if __name__ == "__main__":
    unittest.main()
