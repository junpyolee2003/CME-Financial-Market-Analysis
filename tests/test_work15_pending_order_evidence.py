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
        return dict(IsuCodeVal='MNQZ26',OrdDt='20261020',OvrsFutsOrdNo='private',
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

    def test_separate_cancel_row_with_explicit_order_link_flattens(self):
        original=self.order()
        original.update(OvrsFutsOrdNo='original',OrdDt='20261020')
        cancellation=self.order(canc=1)
        cancellation.update(OvrsFutsOrdNo='cancel',OvrsFutsOrgOrdNo='original',
                            OrdDt='20261020')
        state=self.p.reconcile([],[original,cancellation],[])
        self.assertEqual(state['status'],'FLAT_CONFIRMED')
        self.assertEqual(state['pending_count'],0)

    def test_unlinked_cancel_row_does_not_hide_pending(self):
        original=self.order()
        original.update(OvrsFutsOrdNo='original',OrdDt='20261020')
        cancellation=self.order(canc=1)
        cancellation.update(OvrsFutsOrdNo='cancel',OvrsFutsOrgOrdNo='different',
                            OrdDt='20261020')
        state=self.p.reconcile([],[original,cancellation],[])
        self.assertEqual(state['pending_count'],1)

    def test_duplicate_cancel_row_cannot_overclear(self):
        original=self.order()
        original.update(OvrsFutsOrdNo='original',OrdDt='20261020')
        cancellations=[]
        for number in ('cancel1','cancel2'):
            item=self.order(canc=1)
            item.update(OvrsFutsOrdNo=number,OvrsFutsOrgOrdNo='original',
                        OrdDt='20261020')
            cancellations.append(item)
        with self.assertRaisesRegex(ValueError,'BROKER_ORDER_QUANTITY_INCONSISTENT'):
            self.p.reconcile([],[original,*cancellations],[])

    def test_cancel_link_must_match_date(self):
        original=self.order()
        original.update(OvrsFutsOrdNo='original',OrdDt='20261020')
        cancellation=self.order(canc=1)
        cancellation.update(OvrsFutsOrdNo='cancel',OvrsFutsOrgOrdNo='original',
                            OrdDt='20261021')
        self.assertEqual(self.p.reconcile([],[original,cancellation],[])['pending_count'],1)

    def test_partial_cancel_reports_effective_remainder(self):
        original=self.order(ord=2)
        original.update(OvrsFutsOrdNo='original')
        cancellation=self.order(canc=1)
        cancellation.update(OvrsFutsOrdNo='cancel',OvrsFutsOrgOrdNo='original')
        state=self.p.reconcile([],[original,cancellation],[])
        self.assertEqual(state['pending_count'],1)
        self.assertEqual(state['active_order_evidence'][0]['remaining'],1)
        self.assertEqual(state['status'],'FLAT_WITH_PENDING_OR_UNKNOWN')

    def test_duplicate_broker_order_id_refused(self):
        with self.assertRaisesRegex(ValueError,'BROKER_ORDER_IDENTITY_MISSING_OR_DUPLICATED'):
            self.p.reconcile([],[self.order(),self.order()],[])

    def test_actual_demo_reverse_cancel_link_clears_pending(self):
        original=self.order()
        original.update(OvrsFutsOrdNo='original',OvrsFutsOrgOrdNo='cancel',
                        BnsTpCode='2')
        cancel=self.order(canc=1)
        cancel.update(OvrsFutsOrdNo='cancel',OvrsFutsOrgOrdNo='external',
                      BnsTpCode='2')
        state=self.p.reconcile([],[original,cancel],[])
        self.assertEqual(state['status'],'FLAT_CONFIRMED')
        self.assertEqual(state['pending_count'],0)

    def test_reverse_link_wrong_side_blocks(self):
        original=self.order()
        original.update(OvrsFutsOrdNo='original',OvrsFutsOrgOrdNo='cancel',
                        BnsTpCode='2')
        cancel=self.order(canc=1)
        cancel.update(OvrsFutsOrdNo='cancel',BnsTpCode='1')
        with self.assertRaisesRegex(ValueError,'BROKER_CANCEL_SIDE_MISMATCH'):
            self.p.reconcile([],[original,cancel],[])

    def test_reverse_link_same_day_required(self):
        original=self.order()
        original.update(OvrsFutsOrdNo='original',OvrsFutsOrgOrdNo='cancel')
        cancel=self.order(canc=1)
        cancel.update(OvrsFutsOrdNo='cancel',OrdDt='20261021')
        self.assertEqual(self.p.reconcile([],[original,cancel],[])['pending_count'],1)

    def test_invalid_negative_remainder_is_blocked(self):
        with self.assertRaisesRegex(ValueError,'BROKER_ORDER_QUANTITY_INCONSISTENT'):
            self.p.reconcile([],[self.order(canc=2)],[])

if __name__=='__main__':unittest.main()
