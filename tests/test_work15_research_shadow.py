import unittest
import json
import sqlite3
import tempfile
from pathlib import Path
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from scripts.work15_research_shadow import closed_unchanged,publish,bridge_to_archive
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
    def test_memory_bridge_overlap(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"staged.db"
            with sqlite3.connect(p) as db:
                db.execute("CREATE TABLE raw_bars(contract TEXT,interval_minutes INTEGER,local_date TEXT,local_time TEXT)")
                db.execute("INSERT INTO raw_bars VALUES(?,?,?,?)",("MNQZ26",1,"20261018","191000"))
            class Client:
                def __init__(self):self.calls=0
            client=Client()
            first=dict(rows=[dict(local_date="20261018",local_time="191200")],
                       next_cursor=("20261018","191100"),header_key="")
            # Last page overlaps 19:10; no database mutation.
            def original_fetch(*args,**kwargs):
                return dict(rows=[dict(local_date="20261018",local_time="191100"),
                                  dict(local_date="20261018",local_time="191000")],
                            next_cursor=None,header_key="")
            from unittest.mock import patch
            with patch("scripts.work15_research_shadow.fetch_page",side_effect=original_fetch):
                result=bridge_to_archive(client,"token",first,p,sleep=lambda _:None)
            self.assertEqual(len(result),3)
            with sqlite3.connect(p) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM raw_bars").fetchone()[0],1)
    def test_bridge_exhaustion_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"staged.db"
            with sqlite3.connect(p) as db:
                db.execute("CREATE TABLE raw_bars(contract TEXT,interval_minutes INTEGER,local_date TEXT,local_time TEXT)")
                db.execute("INSERT INTO raw_bars VALUES(?,?,?,?)",("MNQZ26",1,"20261018","191000"))
            page=dict(rows=[dict(local_date="20261018",local_time="191200")],
                      next_cursor=None,header_key="")
            with self.assertRaisesRegex(ValueError,"CURSOR"):
                bridge_to_archive(None,"token",page,p,sleep=lambda _:None)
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
