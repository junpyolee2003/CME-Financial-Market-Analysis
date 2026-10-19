import unittest
from unittest.mock import Mock
from scripts.work15_ls_order_contract_inventory import TRS,contract_for
class Tests(unittest.TestCase):
 def test_order_codes_only(self):
  self.assertEqual(TRS,("CIDBT00100","CIDBT00900","CIDBT01000"))
  with self.assertRaises(ValueError):contract_for("CIDBQ01500")
 def test_unknown_sdk_does_not_enable(self):
  def missing(_):raise ImportError("unavailable")
  r=contract_for("CIDBT00100",missing)
  self.assertFalse(r["available"])
  self.assertEqual(r["order_calls"],0)
 def test_fields_without_secret_values(self):
  one=Mock(is_required=lambda:True)
  model=type("CIDBT00100InBlock1",(),{"model_fields":{"AcntNo":one}})
  module=type("FakeModule",(),{"CIDBT00100InBlock1":model})
  r=contract_for("CIDBT00100",lambda _:module)
  self.assertEqual(r["models"]["CIDBT00100InBlock1"]["required"],["AcntNo"])
  self.assertEqual(r["order_calls"],0)
if __name__=="__main__":unittest.main()
