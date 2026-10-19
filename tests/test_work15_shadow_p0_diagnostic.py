import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.work15_shadow_p0_diagnostic import safe_report,analyze_logs
class Tests(unittest.TestCase):
 def test_redacts_prediction_and_message(self):
  with TemporaryDirectory() as d:
   p=Path(d)/"s.json"
   p.write_text('{"status":"BLOCKED","reason":"RESEARCH_CYCLE_FAILED","account":"secret","research_prediction":{"account":"secret"}}')
   s=str(safe_report(p))
   self.assertNotIn("secret",s)
   self.assertIn("BLOCKED",s)
 def test_logs_only_fields(self):
  inp='{"MESSAGE":"{\\"status\\":\\"BLOCKED\\",\\"api_key\\":\\"secret\\"}"}'
  s=str(analyze_logs(inp))
  self.assertNotIn("secret",s)
if __name__=="__main__":unittest.main()
