import unittest
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from services.trading.bplus.work15.boundary_reconciliation import verified_boundary
END=datetime(2026,10,19,0,10,tzinfo=timezone.utc)
def bar(close="24000.25"):
 t=END.astimezone(ZoneInfo("America/Chicago"))
 return dict(local_date=t.strftime("%Y%m%d"),local_time=t.strftime("%H%M%S"),
             open="24000",high="24001",low="23999",close=close,volume="20")
LABEL=END.astimezone(ZoneInfo("America/Chicago")).strftime("%Y%m%d%H%M%S")
class TestBoundary(unittest.TestCase):
 def test_double_verified(self):
  r=verified_boundary([bar()],[bar()],terminal_label=LABEL,asof=END+timedelta(minutes=3))
  self.assertEqual(len(r),1)
 def test_changed_second_read(self):
  with self.assertRaisesRegex(ValueError,"REVISED"):
   verified_boundary([bar()],[bar("24000.5")],terminal_label=LABEL,asof=END+timedelta(minutes=3))
 def test_nonterminal_label_is_not_eligible(self):
  with self.assertRaisesRegex(ValueError,"NOT_DOUBLE_READ"):
   verified_boundary([bar()],[bar()],terminal_label="20261018180000",asof=END+timedelta(minutes=3))
 def test_nonfinite_bar_denied(self):
  wrong=bar();wrong["close"]="nan"
  with self.assertRaises(ValueError):
   verified_boundary([wrong],[wrong],terminal_label=LABEL,asof=END+timedelta(minutes=3))
 def test_unavailable_terminal(self):
  with self.assertRaisesRegex(ValueError,"NOT_DOUBLE_READ"):
   verified_boundary([bar()],[],terminal_label=LABEL,asof=END+timedelta(minutes=3))
 def test_incomplete(self):
  with self.assertRaisesRegex(ValueError,"TOO_RECENT"):
   verified_boundary([bar()],[bar()],terminal_label=LABEL,asof=END+timedelta(seconds=30))
if __name__=="__main__":unittest.main()
