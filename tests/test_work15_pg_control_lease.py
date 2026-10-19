"""One consolidated offline check for step 3; no real account or orders."""
import tempfile
import unittest
from pathlib import Path
from services.trading.bplus.work15.pg_control_lease import ProgramGardenControl,ControlRejected


class TestProgramGardenControl(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"control.sqlite"
        self.now=[1000.0]
        self.control=ProgramGardenControl(self.path,clock=lambda:self.now[0],ttl_seconds=30)

    def tearDown(self):
        self.control.close()
        self.tmp.cleanup()

    def test_start_heartbeat_and_stop(self):
        state=self.control.start_or_renew("work15-primary")
        gen=state["generation"]
        self.assertTrue(state["workflow_active"])
        self.assertFalse(state["broker_execution_permitted"])
        self.now[0]+=20
        renewed=self.control.start_or_renew("work15-primary",gen)
        self.assertTrue(renewed["workflow_active"])
        self.assertEqual(renewed["generation"],gen)
        stopped=self.control.stop("work15-primary",gen)
        self.assertFalse(stopped["workflow_active"])
        with self.assertRaises(ControlRejected):
            self.control.start_or_renew("work15-primary",gen)

    def test_expiry_fails_closed(self):
        old=self.control.start_or_renew("work15-primary")["generation"]
        self.now[0]+=31
        self.assertFalse(self.control.status()["workflow_active"])
        with self.assertRaises(ControlRejected):
            self.control.start_or_renew("work15-primary",old)
        fresh=self.control.start_or_renew("work15-primary")
        self.assertGreater(fresh["generation"],old)

    def test_old_workflow_cannot_stop_new_run(self):
        old=self.control.start_or_renew("work15-primary")["generation"]
        self.now[0]+=31
        new=self.control.start_or_renew("work15-secondary")["generation"]
        with self.assertRaises(ControlRejected):
            self.control.stop("work15-primary",old)
        self.assertTrue(self.control.status()["workflow_active"])
        self.assertEqual(new,old+1)

    def test_restart_recovers_lease_but_never_broker_permission(self):
        initial=self.control.start_or_renew("work15-primary")
        self.control.close()
        self.control=ProgramGardenControl(self.path,clock=lambda:self.now[0],ttl_seconds=30)
        self.assertEqual(self.control.status()["generation"],initial["generation"])
        self.assertFalse(self.control.status()["broker_execution_permitted"])
        self.now[0]+=31
        self.assertFalse(self.control.status()["workflow_active"])

    def test_overlapping_run_is_rejected(self):
        self.control.start_or_renew("work15-primary")
        with self.assertRaises(ControlRejected):
            self.control.start_or_renew("work15-other")
        with self.assertRaises(ControlRejected):
            self.control.start_or_renew("work15-primary")


if __name__=="__main__":
    unittest.main()
