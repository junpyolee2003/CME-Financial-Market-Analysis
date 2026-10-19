import unittest
from scripts.work15_research_shadow import safe_failure_reason
from services.trading.ls_mnq_history import HistoryError
class TestP0SafeHistory(unittest.TestCase):
 def test_fixed_provider_code(self):
  self.assertEqual(safe_failure_reason(HistoryError("BROKER_REJECTED_CHART")),"BROKER_REJECTED_CHART")
 def test_message_never_leaks(self):
  self.assertEqual(safe_failure_reason(HistoryError("key=SECRET123 account 999")),"UNCLASSIFIED_HISTORY_ERROR")
 def test_non_history_error(self):
  self.assertEqual(safe_failure_reason(ValueError("secret")),"NON_HISTORY_FAILURE")
if __name__=="__main__":unittest.main()
