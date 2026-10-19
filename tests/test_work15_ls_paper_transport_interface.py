import unittest
from services.trading.bplus.work15.ls_paper_transport_interface import (
 LSOfflineTransport,PaperInstruction,TransportBlocked,TRS)
class Tests(unittest.TestCase):
 def test_three_order_tr_identifiers(self):
  self.assertEqual(TRS,("CIDBT00100","CIDBT00900","CIDBT01000"))
 def test_no_transport_can_submit_amend_cancel(self):
  t=LSOfflineTransport()
  for f in (t.new,t.amend,t.cancel):
   with self.assertRaises(TransportBlocked):f()
 def test_no_raw_client_id_or_activation(self):
  t=LSOfflineTransport()
  r=t.inspect(PaperInstruction("signal-0000000041","MNQZ26","BUY",1))
  self.assertFalse(r["execution_permitted"])
  self.assertEqual(r["orders_sent"],0)
  self.assertNotIn("signal-0000000041",str(r))
 def test_conflicting_instruction_lockout(self):
  t=LSOfflineTransport()
  t.inspect(PaperInstruction("signal-0000000042","MNQZ26","BUY",1))
  with self.assertRaises(TransportBlocked):
   t.inspect(PaperInstruction("signal-0000000042","MNQZ26","SELL",1))
  self.assertTrue(t.engine.kill)
if __name__=="__main__":unittest.main()
