import unittest
import json
import tempfile
from pathlib import Path
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from scripts.work15_research_shadow import closed_unchanged,publish
END=datetime(2026,10,19,0,10,tzinfo=timezone.utc)
def row(at=END,close="24000.25"):
    t=at.astimezone(ZoneInfo("America/Chicago"))
    return dict(local_date=t.strftime("%Y%m%d"),local_time=t.strftime("%H%M%S"),
      open="24000",high="24000.5",low="23999.75",close=close,volume="20")
class TestReadOnlyReread(unittest.TestCase):
    def test_double_read_stable(self):
        result=closed_unchanged([row()],[row()],END+timedelta(seconds=30),END+timedelta(seconds=46))
        self.assertEqual(len(result),1)
    def test_revision_block(self):
        with self.assertRaisesRegex(ValueError,"UNSTABLE"):
            closed_unchanged([row()],[row(close="24000.5")],
                END+timedelta(seconds=30),END+timedelta(seconds=46))
    def test_private_atomic_report(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"report.json"
            publish({"status":"BLOCKED","execution_permitted":False},out)
            self.assertFalse(json.loads(out.read_text())["execution_permitted"])
            self.assertEqual(out.stat().st_mode & 0o777,0o600)
            publish({"status":"RESEARCH_ONLY","execution_permitted":False},out)
            self.assertEqual(json.loads(out.read_text())["status"],"RESEARCH_ONLY")
    def test_incomplete_not_used(self):
        with self.assertRaisesRegex(ValueError,"NO_STABLE"):
            closed_unchanged([row(END+timedelta(minutes=1))],
                [row(END+timedelta(minutes=1))],
                END+timedelta(seconds=30),END+timedelta(seconds=46))
if __name__=="__main__":unittest.main()
