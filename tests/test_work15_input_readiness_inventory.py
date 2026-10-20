"""Offline regression: research input inventory never promotes historical staging."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
import pandas as pd
from scripts.work15_input_readiness_inventory import inventory

class InputInventoryTests(unittest.TestCase):
    def test_existing_real_bar_is_counted_but_not_assumed_warm_or_live_history(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'work15_test.sqlite'
            now=pd.Timestamp('2026-10-20T06:00:00Z')
            r=dict(kind='bar',contract='MNQZ26',start_at='2026-10-20T05:58:00+00:00',
                   received_at='2026-10-20T05:59:05+00:00',
                   open=100.0,high=100.0,low=100.0,close=100.0,volume=2)
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE entries(seq INTEGER PRIMARY KEY,key TEXT,payload TEXT)')
                db.execute('CREATE TABLE state(key TEXT,value TEXT)')
                db.execute('INSERT INTO entries(key,payload) VALUES(?,?)',('obs:one',json.dumps(r)))
            info=inventory(path,Path(d)/'missing.sqlite',now=now)
            self.assertEqual(info['accepted_live_bars'],1)
            self.assertEqual(info['distinct_et_calendar_dates'],1)
            self.assertFalse(info['daily_context_available'])
            self.assertFalse(info['staging_automatically_admitted'])
            self.assertFalse(info['execution_permitted'])
            self.assertIn('PRIOR_20DAY_MNQ_CONTEXT_MISSING',info['blockers'])

if __name__=='__main__':
    unittest.main()
