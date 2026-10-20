import sqlite3
import unittest
from types import SimpleNamespace
from services.trading.bplus.work15.fill_protection import FillProtection

class PendingEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        journal=SimpleNamespace(db=self.db,state=lambda:{'unknown_count':0})
        self.p=FillProtection(journal,'MNQZ26')

    def tearDown(self):self.db.close()

    def order(self,ord=1,exe=0,canc=0,rej=0):
        return dict(IsuCodeVal='MNQZ26',OvrsFutsOrdNo='private',
                    OrdQty=ord,ExecQty=exe,CancQty=canc,RjtQty=rej)

    def test_canceled_order_is_not_pending(self):
        state=self.p.reconcile([],[self.order(canc=1)],[])
        self.assertEqual(state['status'],'FLAT_CONFIRMED')
        self.assertEqual(state['pending_count'],0)
        self.assertFalse(state['exit_transport_ready'])

    def test_open_order_reports_sanitized_quantity_evidence(self):
        state=self.p.reconcile([],[self.order()],[])
        self.assertEqual(state['status'],'FLAT_WITH_PENDING_OR_UNKNOWN')
        self.assertEqual(state['pending_count'],1)
        self.assertEqual(state['active_order_evidence'][0]['remaining'],1)
        self.assertNotIn('private',repr(state))

    def test_execution_finished_order_not_pending(self):
        state=self.p.reconcile([],[self.order(exe=1)],[])
        self.assertEqual(state['status'],'FLAT_CONFIRMED')

    def test_invalid_negative_remainder_is_blocked(self):
        with self.assertRaisesRegex(ValueError,'BROKER_ORDER_QUANTITY_INCONSISTENT'):
            self.p.reconcile([],[self.order(canc=2)],[])

if __name__=='__main__':unittest.main()
