import unittest
from datetime import datetime
from scripts.work15_session_gap_audit import boundary_only,regularly_open
class BoundaryTests(unittest.TestCase):
    def test_reopen_boundary(self):
        t=datetime(2026,10,19,17,0)
        self.assertTrue(regularly_open(t))
        self.assertTrue(boundary_only(t))
    def test_normal_minutes_not_boundary(self):
        for t in [datetime(2026,10,19,17,1),datetime(2026,10,19,15,0),datetime(2026,10,17,17,0)]:
            self.assertFalse(boundary_only(t) and regularly_open(t))
    def test_sunday_reopen(self):
        self.assertTrue(boundary_only(datetime(2026,10,18,17,0)))
if __name__=="__main__":unittest.main()
