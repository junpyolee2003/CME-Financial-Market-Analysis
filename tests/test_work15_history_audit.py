import sqlite3,tempfile,unittest
from pathlib import Path
from scripts.work15_history_audit import audit
class AuditTests(unittest.TestCase):
    def test_missing(self):
        self.assertEqual(audit("/definitely/absent/history.sqlite")["status"],"BLOCKED")
    def test_readonly_and_gap(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"h.db"
            with sqlite3.connect(p) as db:
                db.execute("CREATE TABLE raw_bars(contract TEXT, interval_minutes INTEGER, local_date TEXT, local_time TEXT)")
                db.execute("CREATE TABLE bar_revisions(contract TEXT, interval_minutes INTEGER, local_date TEXT, local_time TEXT)")
                db.executemany("INSERT INTO raw_bars VALUES(?,?,?,?)",[
                    ("MNQZ26",1,"20261019","090000"),
                    ("MNQZ26",1,"20261019","090100"),
                    ("MNQZ26",1,"20261019","090300")])
            output=audit(p)
            self.assertEqual(output["unique_bars"],3)
            self.assertEqual(output["within_label_gaps"],1)
            self.assertEqual(output["largest_label_gap_minutes"],1)
            self.assertFalse(output["history_certified"])
            self.assertFalse(output["model_inference_executed"])
            self.assertFalse(output["execution_permitted"])
if __name__=="__main__":unittest.main()
