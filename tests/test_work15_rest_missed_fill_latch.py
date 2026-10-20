import inspect,unittest
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime
class MissedFillSafety(unittest.TestCase):
 def test_rest_fill_mismatch_latches_and_blocks(self):
  source=inspect.getsource(SDKBrokerRuntime.poll)
  segment=source.split("if self.rest_tc_crosscheck.get('status')=='BLOCKED':",1)[1].split("elif not rest_fills",1)[0]
  self.assertIn('self.journal.latch()',segment)
  self.assertIn('self.integrity_fault=True',segment)
  self.assertIn('BROKER_REST_TC_FILL_RECONCILIATION_FAILED',segment)
 def test_untracked_position_latches(self):
  source=inspect.getsource(SDKBrokerRuntime.poll)
  segment=source.split('if unexpected_position:',1)[1].split('remote_orders=',1)[0]
  self.assertIn('self.journal.latch()',segment)
  self.assertIn('BROKER_POSITION_WITHOUT_TRACKED_ENTRY',segment)
 def test_no_automatic_order_or_unlock(self):
  source=inspect.getsource(SDKBrokerRuntime.poll)
  self.assertNotIn('CIDBT00100(',source)
  self.assertNotIn('self.journal.unlatch()',source)
if __name__=='__main__':unittest.main()
