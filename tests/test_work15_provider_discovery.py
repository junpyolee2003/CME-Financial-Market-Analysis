import tempfile,unittest
from pathlib import Path
from scripts.work15_provider_discovery import probe
class DiscoveryTests(unittest.TestCase):
 def test_absent_key_safe(self):
  with tempfile.TemporaryDirectory() as d:
   r=probe(d,fred_key="")
   self.assertFalse(r["fred"]["reachable"])
   self.assertFalse(r["execution_permitted"])
 def test_valid_response_is_not_intraday_attestation(self):
  with tempfile.TemporaryDirectory() as d:
   r=probe(d,fred_key="redacted",fetch=lambda u:{"observations":[]})
   self.assertTrue(r["fred"]["reachable"])
   self.assertFalse(r["fred"]["exact_release_clock_verified"])
 def test_invalid_response_does_not_claim_success(self):
  with tempfile.TemporaryDirectory() as d:
   r=probe(d,fred_key="redacted",fetch=lambda u:{})
   self.assertFalse(r["fred"]["reachable"])
if __name__=="__main__":unittest.main()
