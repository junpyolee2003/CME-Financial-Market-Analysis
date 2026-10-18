import unittest
from datetime import datetime
from scripts.work15_session_gap_audit import regularly_open
class SessionGapTests(unittest.TestCase):
    def test_weekend(self):
        self.assertFalse(regularly_open(datetime(2026,10,17,14)))
        self.assertFalse(regularly_open(datetime(2026,10,18,16,59)))
        self.assertTrue(regularly_open(datetime(2026,10,18,17,0)))
    def test_daily_break(self):
        self.assertFalse(regularly_open(datetime(2026,10,19,16,30)))
        self.assertTrue(regularly_open(datetime(2026,10,19,17,0)))
    def test_afternoon_halt(self):
        self.assertFalse(regularly_open(datetime(2026,10,19,15,20)))
        self.assertTrue(regularly_open(datetime(2026,10,19,15,30)))
    def test_friday_close(self):
        self.assertFalse(regularly_open(datetime(2026,10,16,16,0)))
        self.assertTrue(regularly_open(datetime(2026,10,16,15,0)))
if __name__=="__main__":unittest.main()
