import unittest
from unittest.mock import Mock
from services.trading.bplus.work15.ls_demo_wire_and_events import (
 TR_FIELDS,build_sdk_block,BrokerContractBlocked,NormalizedEvent,OfflineBrokerEventLedger)
class Tests(unittest.TestCase):
 def sample(self,tr):
  fields={name:"A" for name in TR_FIELDS[tr]}
  fields["IsuCodeVal"]="MNQZ26"
  fields["OrdDt"]="20261019"
  if "OrdQty" in fields:fields["OrdQty"]=1
  return fields
 def test_three_tr_contracts_and_no_transport(self):
  self.assertEqual(set(TR_FIELDS),{"CIDBT00100","CIDBT00900","CIDBT01000"})
  self.assertNotIn("req_async",build_sdk_block.__code__.co_names)
 def test_missing_field_rejected(self):
  p=self.sample("CIDBT00100");del p["CndiOrdPrc"]
  with self.assertRaises(BrokerContractBlocked):build_sdk_block("CIDBT00100",p)
 def test_order_quantity_and_date_rejected(self):
  p=self.sample("CIDBT00100");p["OrdQty"]=2
  with self.assertRaises(BrokerContractBlocked):build_sdk_block("CIDBT00100",p)
  p=self.sample("CIDBT01000");p["OrdDt"]="tomorrow"
  with self.assertRaises(BrokerContractBlocked):build_sdk_block("CIDBT01000",p)
 def test_sdk_block_constructed_not_sent(self):
  tr="CIDBT01000"
  class Model:
   def __init__(self,**kwargs):self.values=kwargs
  fake=type("Module",(),{tr+"InBlock1":Model})
  m=build_sdk_block(tr,self.sample(tr),importer=lambda _:fake)
  self.assertEqual(m.values["IsuCodeVal"],"MNQZ26")
 def test_missing_sdk_fails_closed(self):
  def missing(_):raise ImportError()
  with self.assertRaises(BrokerContractBlocked):
   build_sdk_block("CIDBT01000",self.sample("CIDBT01000"),importer=missing)
 def test_raw_unattested_event_rejected(self):
  l=OfflineBrokerEventLedger()
  l.attach_order_mapping("broker-1","signal-1")
  with self.assertRaises(BrokerContractBlocked):
   l.ingest(NormalizedEvent("TC3","broker-1","signal-1","MNQZ26","FILL","fill-1",1))
 def test_three_events_and_dedup(self):
  l=OfflineBrokerEventLedger();l.attach_order_mapping("broker-1","signal-1")
  for channel,kind in (("TC1","ACCEPT"),("TC2","REPLY")):
   l.ingest(NormalizedEvent(channel,"broker-1","signal-1","MNQZ26",kind),attested=True)
  f=NormalizedEvent("TC3","broker-1","signal-1","MNQZ26","FILL","fill-1",1)
  l.ingest(f,attested=True)
  self.assertEqual(l.ingest(f,attested=True)["status"],"DUPLICATE_EVENT_IGNORED")
  self.assertEqual(l.summary()["unique_fills"],1)
  self.assertTrue(l.summary()["kill"])
 def test_conflicting_fill_replay_locked(self):
  l=OfflineBrokerEventLedger();l.attach_order_mapping("broker-1","signal-1")
  l.ingest(NormalizedEvent("TC3","broker-1","signal-1","MNQZ26","FILL","fill-1",1),attested=True)
  with self.assertRaises(BrokerContractBlocked):
   l.ingest(NormalizedEvent("TC3","broker-1","signal-1","MNQZ26","FILL","fill-1",2),attested=True)
 def test_broker_id_collision_locked(self):
  l=OfflineBrokerEventLedger();l.attach_order_mapping("broker-1","signal-1")
  with self.assertRaises(BrokerContractBlocked):l.attach_order_mapping("broker-1","signal-2")
  self.assertTrue(l.kill)
 def test_broker_mapping_mismatch(self):
  l=OfflineBrokerEventLedger()
  with self.assertRaises(BrokerContractBlocked):
   l.ingest(NormalizedEvent("TC1","unknown","signal","MNQZ26","ACCEPT"),attested=True)
  self.assertTrue(l.kill)
if __name__=="__main__":unittest.main()
