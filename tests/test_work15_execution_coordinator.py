"""No broker traffic: coordinator fail-closed offline coverage."""
import asyncio,tempfile,unittest
from pathlib import Path
from unittest.mock import MagicMock
from services.trading.bplus.work15.execution_coordinator import CloudExecutionCoordinator,RuntimeAdapters
from services.trading.bplus.work15.cloud_order_loop import Work15CloudOrderLoop,TradingLoopBlocked
from services.trading.bplus.work15.pg_control_lease import ProgramGardenControl
from services.trading.bplus.work15.ls_demo_sdk_adapter import LSDEMOAdapter

class CoordinatorTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory()
  self.c=ProgramGardenControl(Path(self.tmp.name)/"pg.sqlite")
  self.owner=Work15CloudOrderLoop(control=self.c,adapter=LSDEMOAdapter(MagicMock()),expected_contract="MNQZ26")
  self.co=CloudExecutionCoordinator(self.owner)
 def tearDown(self):
  self.c.close();self.tmp.cleanup()
 def test_no_control_fails(self):
  self.assertIn("PG_LEASE_NOT_ACTIVE",self.co.readiness()["blockers"])
 def test_control_does_not_install_broker_evidence(self):
  gen=self.c.start_or_renew("work15-primary")["generation"]
  x=self.co.readiness()
  self.assertEqual(x["status"],"BLOCKED")
  self.assertIn("BROKER_EVIDENCE_PROVIDER_MISSING",x["blockers"])
  self.assertIn("PROTECTIVE_MANAGER_MISSING",x["blockers"])
  self.assertFalse(x["actual_order_success_attested"])
 def test_stop_cannot_unlock_missing_broker(self):
  gen=self.c.start_or_renew("work15-primary")["generation"]
  self.c.stop("work15-primary",gen)
  self.assertIn("PG_LEASE_NOT_ACTIVE",self.co.readiness()["blockers"])

if __name__=="__main__":unittest.main()
