import unittest
from unittest.mock import patch,Mock
from scripts.work15_readonly_orders_fills import blocks,ALLOWED,classify_no_data
class Tests(unittest.TestCase):
 def test_only_account_read_trs(self):
  self.assertEqual(ALLOWED,("CIDBQ01800","CIDBQ02400"))
 def test_no_non_mnq_contract(self):
  with self.assertRaises(ValueError):blocks("ADM23","20261019")
 def test_explicit_fields_no_write_operation(self):
  a=Mock();b=Mock();a.model_dump.return_value={};b.model_dump.return_value={}
  class FakeClass:
   def __init__(self,**kwargs):self.data=kwargs
  mod=Mock(CIDBQ01800InBlock1=FakeClass,CIDBQ02400InBlock1=FakeClass)
  with patch("scripts.work15_readonly_orders_fills.importlib.import_module",return_value=mod):
   r=blocks("MNQZ26","20261019")
  self.assertEqual(r["CIDBQ01800"].data["OrdDt"],"20261019")
  self.assertEqual(r["CIDBQ02400"].data["ThdayTpCode"],"0")
  self.assertEqual(r["CIDBQ02400"].data["OvrsDrvtFnoTpCode"],"F")
 def test_code_00707_remains_unverified_even_if_pattern_matches(self):
  with patch("programgarden_finance.ls.overseas_futureoption.extension.tracker.is_no_data_response",return_value=True):
   r=classify_no_data("CIDBQ01800",{"rsp_cd":"00707","rsp_msg":"account private 123"})
  self.assertTrue(r["sdk_no_data_pattern_match"])
  self.assertNotIn("private",str(r))
  self.assertIn("NOT_ACCOUNT_ATTESTED",r["classification"])
 def test_code_not_matching_stays_unresolved(self):
  with patch("programgarden_finance.ls.overseas_futureoption.extension.tracker.is_no_data_response",return_value=False):
   r=classify_no_data("CIDBQ01800",{"rsp_cd":"00707","rsp_msg":"some reply"})
  self.assertFalse(r["sdk_no_data_pattern_match"])
if __name__=="__main__":unittest.main()
