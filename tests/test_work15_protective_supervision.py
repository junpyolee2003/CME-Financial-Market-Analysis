"""Static protective gate tests; no SDK requests."""
import unittest
from dataclasses import replace
from services.trading.bplus.work15.protective_supervision import BrokerProtectionSnapshot,protective_disposition

class ProtectionTests(unittest.TestCase):
    def complete(self,**changes):
        base=BrokerProtectionSnapshot(
            account_identity_verified=True,complete_order_pages=True,
            complete_position_pages=True,order_state_reconciled=True,
            position_state_reconciled=True,pending_order_count=0,
            open_position_count=0,unresolved_remote_commands=0)
        return replace(base,**changes)
    def test_empty_unattested_is_not_flat(self):
        r=protective_disposition(control_active=False,evidence=BrokerProtectionSnapshot())
        self.assertFalse(r["confirmed_flat"])
        self.assertTrue(r["requires_operator_recovery"])
    def test_verified_flat_even_when_pg_stopped(self):
        r=protective_disposition(control_active=False,evidence=self.complete())
        self.assertTrue(r["confirmed_flat"])
        self.assertFalse(r["new_entries_safe"])
    def test_open_position_without_protection_blocks(self):
        r=protective_disposition(control_active=False,evidence=self.complete(open_position_count=1))
        self.assertFalse(r["existing_exposure_protected"])
        self.assertIn("PROTECTIVE_MANAGEMENT_NOT_ATTESTED",r["reasons"])
    def test_open_position_with_protection(self):
        r=protective_disposition(control_active=False,evidence=self.complete(
            open_position_count=1,protective_manager_active=True,protective_orders_verified=True))
        self.assertTrue(r["existing_exposure_protected"])
        self.assertFalse(r["new_entries_safe"])
    def test_unknown_order_is_recovery(self):
        r=protective_disposition(control_active=True,evidence=self.complete(unresolved_remote_commands=1))
        self.assertTrue(r["requires_operator_recovery"])
        self.assertFalse(r["new_entries_safe"])
    def test_unaudited_position_zero_is_not_flat(self):
        r=protective_disposition(control_active=False,evidence=self.complete(
            complete_position_pages=False))
        self.assertFalse(r["confirmed_flat"])

if __name__=="__main__":unittest.main()
