import unittest
from scripts.work15_account_readonly_probe import summarize,TRS
class Tests(unittest.TestCase):
 def test_no_account_payload_exposed(self):
  a=summarize({"rsp_cd":"00000","AcntNo":"123","cash":900000,"Pwd":"secret"},"CIDBQ01500")
  self.assertFalse(a["account_read_verified"])
  self.assertNotIn("123",str(a))
  self.assertNotIn("900000",str(a))
  self.assertNotIn("secret",str(a))
 def test_only_readonly_tr(self):
  self.assertEqual(TRS,("CIDBQ01500","CIDBQ03000"))
  self.assertFalse(summarize({},"CIDBQ03000")["account_read_verified"])
if __name__=="__main__":unittest.main()
