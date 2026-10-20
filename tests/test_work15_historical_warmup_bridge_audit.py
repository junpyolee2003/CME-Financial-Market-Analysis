"""Staging audit must never grant live-execution feature provenance."""
import sqlite3,tempfile,unittest
from pathlib import Path
from scripts.work15_historical_warmup_bridge_audit import audit_warmup

class HistoricalBridgeAuditTest(unittest.TestCase):
    def test_unverified_staging_remains_read_only(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'staging.sqlite'
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE raw_bars(contract TEXT,interval_minutes INTEGER,local_date TEXT,local_time TEXT,o TEXT,h TEXT,l TEXT,c TEXT,volume TEXT)')
                db.execute('CREATE TABLE bar_revisions(contract TEXT,interval_minutes INTEGER)')
                for minute in range(15):
                    db.execute('INSERT INTO raw_bars VALUES(?,?,?,?,?,?,?,?,?)',
                               ('MNQZ26',1,'20261020',f'12{minute:02d}00','100','101','99','100','5'))
            result=audit_warmup(path)
            self.assertEqual(result['historical_bars'],15)
            self.assertFalse(result['automatic_live_promotion'])
            self.assertFalse(result['execution_permitted'])
            self.assertTrue(all(not x['verified'] for x in result['hypotheses']))
            self.assertEqual(len(result['hypotheses']),3)
            self.assertTrue(all('session_by_label_policy' in x for x in result['hypotheses']))
            self.assertTrue(all('regular_session_fraction' in x['session_by_label_policy']['START'] for x in result['hypotheses']))

if __name__=='__main__':unittest.main()
