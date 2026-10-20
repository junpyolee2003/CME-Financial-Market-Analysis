"""o3103 research source is separate from live OVC model observations."""
import sqlite3,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
from services.trading.bplus.work15.chart_source import stage_chart_page
class ChartSourceTests(unittest.TestCase):
    def test_completed_chart_staged_immutably_and_never_certified(self):
        at=datetime(2026,10,20,7,15,tzinfo=timezone.utc)
        local=at.astimezone(ZoneInfo('America/Chicago'))
        row={'local_date':local.strftime('%Y%m%d'),'local_time':local.strftime('%H%M%S'),
             'open':'30000','high':'30001','low':'29999','close':'30000.25','volume':'5'}
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/'chart.sqlite'
            out=stage_chart_page([row],'MNQZ26',at+timedelta(seconds=15),path=p)
            self.assertEqual(out['accepted'],1)
            self.assertFalse(out['execution_permitted'])
            repeat=stage_chart_page([row],'MNQZ26',at+timedelta(seconds=18),path=p)
            self.assertEqual(repeat['accepted'],0)
            other=dict(row,close='30000.5')
            changed=stage_chart_page([other],'MNQZ26',at+timedelta(seconds=24),path=p)
            self.assertEqual(changed['conflicts'],1)
            with sqlite3.connect(p) as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM chart_minute').fetchone()[0],1)
    def test_future_chart_is_excluded(self):
        at=datetime(2026,10,20,7,15,tzinfo=timezone.utc)
        local=at.astimezone(ZoneInfo('America/Chicago'))
        row={'local_date':local.strftime('%Y%m%d'),'local_time':local.strftime('%H%M%S'),
             'open':'30000','high':'30001','low':'29999','close':'30000.25','volume':'5'}
        with tempfile.TemporaryDirectory() as root:
            out=stage_chart_page([row],'MNQZ26',at-timedelta(seconds=1),path=Path(root)/'no.sqlite')
            self.assertEqual(out['accepted'],0)
if __name__=='__main__':unittest.main()
