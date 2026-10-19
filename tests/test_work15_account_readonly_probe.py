import unittest
from scripts.work15_account_readonly_probe import summarize,TRS,safe_message
class Tests(unittest.TestCase):
 def test_no_account_payload_exposed(self):
  a=summarize({"rsp_cd":"00000","AcntNo":"123","cash":900000,"Pwd":"secret"},"CIDBQ01500")
  self.assertFalse(a["account_read_verified"])
  self.assertNotIn("123",str(a))
  self.assertNotIn("900000",str(a))
  self.assertNotIn("secret",str(a))
 def test_message_is_categorized_not_echoed(self):
  msg="계좌번호 1234567890 비밀번호 확인"
  r=summarize({"rsp_cd":"00707","rsp_msg":msg},"CIDBQ01500")
  self.assertNotIn("1234567890",str(r))
  self.assertNotIn(msg,str(r))
  self.assertIn("ACCOUNT_REQUIRED",r["broker_message_categories"])
 def test_only_readonly_tr(self):
  self.assertEqual(TRS,("CIDBQ01500","CIDBQ03000"))
  self.assertFalse(summarize({},"CIDBQ03000")["account_read_verified"])
if __name__=="__main__":unittest.main()
