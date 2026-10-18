import unittest
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from services.trading.bplus.work15.rest_stability import compare_reads
UTC=timezone.utc
END=datetime(2026,10,19,7,0,tzinfo=UTC)
def row(t=END,close="24000.25"):
    z=t.astimezone(ZoneInfo("America/Chicago"))
    return dict(local_date=z.strftime("%Y%m%d"),local_time=z.strftime("%H%M%S"),
                open="24000",high="24000.5",low="23999.75",close=close,volume="12")
def check(a,b,first=END+timedelta(seconds=30),second=END+timedelta(seconds=50)):
    return compare_reads(a,b,contract="MNQZ26",first_at=first,second_at=second)
class StabilityTests(unittest.TestCase):
    def test_stable_is_not_certified(self):
        r=check([row()],[row()])
        self.assertEqual(r["stable_count"],1)
        self.assertFalse(r["provider_clock_verified"])
        self.assertFalse(r["execution_permitted"])
    def test_revision_blocks(self):
        r=check([row()],[row(close="24000.5")])
        self.assertEqual(r["stable_count"],0)
        self.assertEqual(len(r["revised_ends"]),1)
    def test_in_progress_not_promoted(self):
        r=check([row(END+timedelta(minutes=1))],[row(END+timedelta(minutes=1))])
        self.assertEqual(r["stable_count"],0)
    def test_duplicate_rejected(self):
        self.assertEqual(check([row(),row()],[row()])["reason"],"UNVERIFIED_CHART_OR_CLOCK")
    def test_bad_spacing(self):
        self.assertEqual(check([row()],[row()],second=END+timedelta(seconds=31))["reason"],"BAD_RECHECK_SPACING")
    def test_naive_time(self):
        self.assertEqual(check([row()],[row()],first=END.replace(tzinfo=None))["reason"],"UNVERIFIED_CHART_OR_CLOCK")
    def test_bad_tick(self):
        r=row();r["close"]="24000.1"
        self.assertEqual(check([r],[r])["reason"],"UNVERIFIED_CHART_OR_CLOCK")
if __name__=="__main__":unittest.main()
