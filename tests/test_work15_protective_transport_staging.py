"""Regression against duplicate-staging of protective exit/cancel commands."""
import inspect
import unittest
from services.trading.bplus.work15.paper_execution import PaperExecution
from services.trading.bplus.work15.ls_demo_sdk_adapter import LSDEMOAdapter

class ProtectiveTransportStaging(unittest.TestCase):
    def test_supervisor_does_not_pre_stage_sdk_command(self):
        src=inspect.getsource(PaperExecution.transmit_reduction)
        self.assertNotIn('self.j.stage(command,tr,raw)',src)
        self.assertIn("self.db.execute('SELECT 1 FROM command WHERE id=?'",src)
        self.assertIn('self.adapter._transmit_once(operation,command,block,timeout=10)',src)
    def test_transport_is_only_owner_of_stage_and_uncertain(self):
        src=inspect.getsource(LSDEMOAdapter._transmit_once)
        self.assertIn('self.journal.stage(client_id,tr,data)',src)
        self.assertIn('self.journal.mark_uncertain(client_id)',src)
        self.assertIn('self.journal.latch()',src)
    def test_entry_remains_locked_without_protection_proof(self):
        src=inspect.getsource(PaperExecution.prepare)
        self.assertIn("self.r.fill_manager.status().get('exit_transport_ready') is True",src)
        self.assertIn('DEPLOYMENT_ENTRY_LOCK_ACTIVE',src)

if __name__=='__main__':unittest.main()
