import tempfile,unittest
from pathlib import Path
from services.trading.bplus.work15.ls_p1_private_authority import analyze,TRS
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal
class TestPrivateBrokerEvidence(unittest.TestCase):
 def test_full_read_with_unverified_identity_is_blocked(self):
  with tempfile.TemporaryDirectory() as d:
   j=BrokerCommandJournal(Path(d)/"j.db")
   data={tr:{"status_code":200,"rsp_cd":"00707","header":{"ok":"yes"},
    "block1":{"AcntNo":"TEST_ACCOUNT"},"block2":[]} for tr in TRS}
   result=analyze(data,j)
   self.assertTrue(result["identity_consistent"])
   self.assertFalse(result["authoritative_reconciliation_complete"])
   self.assertIn("PAGINATION_COMPLETENESS_NOT_ATTESTED",result["reasons"])
   self.assertNotIn("TEST_ACCOUNT",str(result))
   j.close()
 def test_disagreeing_accounts_blocks(self):
  with tempfile.TemporaryDirectory() as d:
   j=BrokerCommandJournal(Path(d)/"j.db")
   data={tr:{"status_code":200,"header":{"ok":1},
    "block1":{"AcntNo":tr},"block2":[]} for tr in TRS}
   report=analyze(data,j)
   self.assertIn("BROKER_ACCOUNT_IDENTITY_UNVERIFIED",report["reasons"])
   j.close()
if __name__=="__main__":unittest.main()
