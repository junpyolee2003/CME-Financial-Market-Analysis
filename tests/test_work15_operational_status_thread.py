"""Regression for Work15 status HTTP 503 caused by cross-thread SQLite reads."""
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal
from services.trading.bplus.work15.ls_broker_tc_recovery import TCReceiptStore
from services.trading.bplus.work15.fill_protection import FillProtection
from services.trading.bplus.work15.paper_execution import PaperExecution

class OperationalStatusThreadTests(unittest.TestCase):
    def test_sync_http_status_does_not_query_owner_thread_sqlite(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = SDKBrokerRuntime(folder)
            runtime.journal = BrokerCommandJournal(Path(folder) / "broker.sqlite")
            try:
                runtime.tc_store = TCReceiptStore(runtime.journal)
                runtime.fill_manager = FillProtection(runtime.journal, "MNQZ26")
                runtime.session = object()
                runtime.paper = PaperExecution(runtime)
                runtime.rest_tc_crosscheck = {
                    "status": "TC_BROKER_FILLS_AGREE_RESEARCH_ONLY",
                    "rest_fill_count": 2,
                    "execution_permitted": False,
                }
                runtime.report = {
                    "status": "REST_ONLY_ACKLESS_OBSERVING",
                    "blockers": ["BROKER_TC_STREAM_UNPROVEN_ENTRY_BLOCKED"],
                    "protection": {"status": "FLAT_CONFIRMED", "exit_transport_ready": False},
                    "unknown_commands": 0,
                    "journal_kill_latched": True,
                }
                # Same threading arrangement as FastAPI sync routes:
                # the journal was opened on this thread, HTTP reads on another.
                with ThreadPoolExecutor(max_workers=1) as executor:
                    response = executor.submit(runtime.status).result(timeout=5)
                self.assertEqual(response["status"], "REST_ONLY_ACKLESS_OBSERVING")
                self.assertTrue(response["operational_readiness"]["journal_kill_latched"])
                self.assertTrue(response["operational_readiness"]["broker_event_transport_observed_historically"])
                self.assertFalse(response["operational_readiness"]["protection_dispatch_attested"])
                self.assertFalse(response["operational_readiness"]["execution_permitted"])
            finally:
                runtime.journal.close()

if __name__=="__main__":
    unittest.main()
