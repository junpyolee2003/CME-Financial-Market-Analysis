import tempfile,unittest
from pathlib import Path
from scripts.work15_unified_preflight import audit
class Tests(unittest.TestCase):
 def test_missing_inputs_fail_closed(self):
  with tempfile.TemporaryDirectory() as d:
   r=audit(d,env={})
   self.assertFalse(r["production_ready"])
   self.assertFalse(r["execution_permitted"])
   self.assertIn("FRED_KEY_NOT_AVAILABLE_ON_VM",r["blockers"])
 def test_secret_values_never_exposed(self):
  with tempfile.TemporaryDirectory() as d:
   r=audit(d,env={"FRED_API_KEY":"should-not-display-123",
                  "EODHD_API_KEY":"should-not-display-456"})
   self.assertTrue(r["vm_credentials_configured"]["FRED_API_KEY"])
   self.assertNotIn("should-not-display",str(r))
 def test_historical_calendar_not_live_data(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"data/raw/alfred/release_calendar.csv"
   p.parent.mkdir(parents=True)
   p.write_text("date,series_id\n")
   r=audit(d,env={})
   self.assertTrue(r["file_inventory"]["fred_calendar"]["exists"])
   self.assertIn("NO_LIVE_MACRO_OBSERVATIONS",r["blockers"])
if __name__=="__main__":unittest.main()
