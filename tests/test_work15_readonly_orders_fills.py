import unittest
from unittest.mock import patch,Mock
from scripts.work15_readonly_orders_fills import blocks,ALLOWED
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
if __name__=="__main__":unittest.main()
