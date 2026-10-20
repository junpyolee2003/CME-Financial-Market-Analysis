"""A chart/history merge must remain research-only and reject overlap conflicts."""
import json,sqlite3,tempfile,unittest
from pathlib import Path
from scripts.work15_o3103_research_feature_bridge import read_bridge

class BridgeTests(unittest.TestCase):
    def test_matching_overlap_and_conflict(self):
        with tempfile.TemporaryDirectory() as root:
            h=Path(root)/'history.sqlite';c=Path(root)/'chart.sqlite'
            with sqlite3.connect(h) as db:
                db.execute('CREATE TABLE raw_bars(contract TEXT,interval_minutes INTEGER,local_date TEXT,local_time TEXT,o TEXT,h TEXT,l TEXT,c TEXT,volume TEXT)')
                db.execute('CREATE TABLE bar_revisions(contract TEXT,interval_minutes INTEGER)')
                db.execute('INSERT INTO raw_bars VALUES(?,?,?,?,?,?,?,?,?)',
                    ('MNQZ26',1,'20261020','021500','100','101','99','100','5'))
            payload=dict(contract='MNQZ26',source='LS_DEMO_O3103_CHART_RESEARCH',
                clock_policy='CHICAGO_END_HYPOTHESIS',execution_permitted=False,
                start_at='2026-10-20T07:14:00+00:00',
                open='100',high='101',low='99',close='100',volume='5')
            with sqlite3.connect(c) as db:
                db.execute('CREATE TABLE chart_minute(id TEXT,digest TEXT,payload TEXT)')
                db.execute('INSERT INTO chart_minute VALUES(?,?,?)',('a','digest',json.dumps(payload)))
            z,meta=read_bridge(h,c)
            self.assertIsNotNone(z)
            self.assertEqual(meta['overlaps'],1)
            self.assertEqual(meta['chart_minutes_added'],0)
            payload['close']='100.25'
            with sqlite3.connect(c) as db:
                db.execute('UPDATE chart_minute SET payload=?',(json.dumps(payload),))
            z,meta=read_bridge(h,c)
            self.assertIsNone(z)
            self.assertEqual(meta['reason'],'OHLCV_OVERLAP_CONFLICT')
if __name__=='__main__':unittest.main()
