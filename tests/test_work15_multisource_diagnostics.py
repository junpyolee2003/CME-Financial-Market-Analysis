import unittest
from urllib.error import HTTPError
from scripts.work15_multisource_collect import safe_failure
from scripts.work15_official_rss import collect
class DiagnosticsTests(unittest.TestCase):
 def test_import_error_is_actionable_and_does_not_echo_secrets(self):
  output=safe_failure(ImportError("secret-provider-token-must-not-leak"))
  self.assertEqual(output["reason_class"],"ImportError")
  self.assertEqual(output["action"],"CHECK_PARQUET_ENGINE_IN_WORK15_VENV")
  self.assertNotIn("secret-provider-token",str(output))
 def test_bls_http_access_denial_is_reported_not_bypassed(self):
  def forbidden(url):
   raise HTTPError(url,403,"Forbidden",{},None)
  _,statuses=collect(feeds={"BLS_CPI":"https://www.bls.gov/feed/cpi.rss"},fetch=forbidden)
  self.assertEqual(statuses[0]["http_status"],403)
  self.assertEqual(statuses[0]["status"],"FAILED")
if __name__=="__main__":unittest.main()
