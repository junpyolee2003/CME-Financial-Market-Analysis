import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timezone
from ingestion.worker import envelope, Spool, secure_directory

class IngestionTests(unittest.TestCase):
    def test_rejects_shared_directory_before_permission_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "unrelated.txt").write_text("keep")
            with self.assertRaises(ValueError):
                secure_directory(path)
            self.assertEqual((path / "unrelated.txt").read_text(), "keep")
        with self.assertRaises(ValueError):
            secure_directory(Path(Path.cwd().anchor))

    def test_envelope(self):
        message = SimpleNamespace(raw_text=" CPI ABOVE EXPECTATIONS ", id=12, date=datetime.now(timezone.utc))
        data = envelope("WalterBloomberg", message)
        self.assertEqual(data["messageUrl"], "https://t.me/WalterBloomberg/12")
        self.assertEqual(data["text"], "CPI ABOVE EXPECTATIONS")
        self.assertTrue(data["receivedAt"].endswith("Z"))
        self.assertIsNone(envelope("OtherChannel", message))
        message.raw_text = " "
        self.assertIsNone(envelope("FinancialJuice", message))

    def test_durable_idempotent_spool_and_monotonic_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "spool.sqlite3"
            spool = Spool(path)
            payload = {"channelName": "FinancialJuice", "telegramMessageId": 99}
            spool.put(payload)
            spool.put(payload)
            spool.checkpoint("FinancialJuice", 99)
            spool.checkpoint("FinancialJuice", 5)
            spool.db.close()
            reopened = Spool(path)
            self.assertEqual(reopened.cursor("FinancialJuice"), 99)
            self.assertEqual(reopened.db.execute("SELECT count(*) FROM outbox").fetchone()[0], 1)
            reopened.db.close()

if __name__ == "__main__":
    unittest.main()
