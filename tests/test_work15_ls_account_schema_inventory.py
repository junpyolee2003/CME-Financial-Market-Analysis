import unittest
from unittest.mock import Mock
from scripts.work15_ls_account_schema_inventory import inspect_schema
class TestInventory(unittest.TestCase):
 def test_schema_required_fields_flagged(self):
  a=Mock();a.model_fields={"AccountNo":Mock(is_required=lambda:True),"Page":Mock(is_required=lambda:False)}
  b=Mock();b.model_fields={"block1":object(),"block2":object()}
  fake=Mock(CIDBQ01800InBlock1=a,CIDBQ01800Response=b)
  r=inspect_schema("CIDBQ01800",lambda _:fake)
  self.assertTrue(r["requires_explicit_payload"])
  self.assertEqual(r["required_input_names"],["AccountNo"])
  self.assertFalse(r["read_performed"])
 def test_missing_sdk_fails_closed(self):
  def missing(_):raise ImportError("not installed")
  r=inspect_schema("CIDBQ02400",missing)
  self.assertFalse(r["sdk_available"])
  self.assertFalse(r["permission_verified"])
if __name__=="__main__":unittest.main()
