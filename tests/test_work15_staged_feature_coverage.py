"""Work15 staged feature coverage remains research-only."""
import sqlite3,tempfile,unittest
from pathlib import Path
from scripts.work15_staged_feature_coverage import analyze

class StagedCoverageTests(unittest.TestCase):
    def test_contiguous_history_is_not_certified(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'history.sqlite'
            with sqlite3.connect(path) as db:
                db.execute("""CREATE TABLE raw_bars(
                    contract TEXT,interval_minutes INTEGER,local_date TEXT,
                    local_time TEXT,o TEXT,h TEXT,l TEXT,c TEXT,volume TEXT)""")
                db.execute("CREATE TABLE bar_revisions(contract TEXT,interval_minutes INTEGER)")
                for i in range(525):
                    hour=7+i//60
                    minute=(i+1)%60
                    hour=7+(i+1)//60
                    day='20261020'
                    # Hours 07:00..15:44 Chicago, within regular trading session
                    db.execute('INSERT INTO raw_bars VALUES(?,?,?,?,?,?,?,?,?)',
                        ('MNQZ26',1,day,f'{hour:02d}{minute:02d}00',
                         '100','101','99','100','5'))
            result=analyze(path)
            self.assertEqual(result['maximum_contiguous_m15_candles'],35)
            self.assertTrue(result['m15_warmup_candidate'])
            self.assertFalse(result['day_context_candidate'])
            self.assertFalse(result['history_certified'])
            self.assertFalse(result['execution_permitted'])
            self.assertFalse(result['model_input_admitted'])
if __name__=='__main__':unittest.main()
