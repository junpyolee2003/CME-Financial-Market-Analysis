import sqlite3
import tempfile
import unittest
from pathlib import Path
from datetime import datetime,timezone
from services.trading.bplus.work15.market_evidence_status import report

class MarketReportTests(unittest.TestCase):
    def test_no_db(self):
        with tempfile.TemporaryDirectory() as d:
            r=report(Path(d)/"work15_missing.sqlite")
            self.assertEqual(r["status"],"NO_MARKET_EVIDENCE")
            self.assertFalse(r["execution_permitted"])
    def test_existing_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"work15_evidence.sqlite"
            with sqlite3.connect(p) as db:
                db.execute("CREATE TABLE matched_bar (id TEXT PRIMARY KEY,digest TEXT NOT NULL,raw TEXT NOT NULL)")
                db.execute("INSERT INTO matched_bar VALUES (?,?,?)",
                           ("MNQZ26:2026-10-20T00:00:00+00:00","d","{}"))
            r=report(p,contract="MNQZ26",
                 now=datetime(2026,10,20,0,1,tzinfo=timezone.utc))
            self.assertEqual(r["matched_minutes"],1)
            self.assertEqual(r["last_bar_age_seconds"],60)
            self.assertFalse(r["certified_operational_bars"])
if __name__=="__main__":unittest.main()
