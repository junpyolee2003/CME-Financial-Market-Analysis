"""Research minute store is non-executable and idempotent."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from services.trading.bplus.work15.research_minute_store import stage

class StoreTests(unittest.TestCase):
    def test_separate_store_and_conflict(self):
        row=dict(status='UNCERTIFIED_CANDIDATE',contract='MNQZ26',
                 start_at='2026-10-23T20:58:00+00:00',
                 end_at='2026-10-23T20:59:00+00:00',
                 open=25000.,high=25001.,low=24999.,close=25000.5,volume=20)
        with tempfile.TemporaryDirectory() as folder:
            db=Path(folder)/'research.sqlite'
            self.assertEqual(stage(row,path=db)['status'],'RESEARCH_MINUTE_STORED')
            self.assertTrue(stage(row,path=db)['duplicate'])
            self.assertEqual(stage({**row,'close':25000.75},path=db)['status'],
                             'RESEARCH_MINUTE_CONFLICT')
            with sqlite3.connect(db) as con:
                payload=con.execute('SELECT payload FROM research_minute').fetchone()[0]
            self.assertIn('"execution_permitted": false',payload)
            self.assertIn('"provider_clock_verified": false',payload)

    def test_requires_uncertified_candidate(self):
        self.assertEqual(stage(dict(status='BLOCKED'))['status'],
                         'RESEARCH_MINUTE_REJECTED')

if __name__=='__main__':
    unittest.main()
