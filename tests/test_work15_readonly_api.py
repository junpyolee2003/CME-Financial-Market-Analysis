import tempfile,unittest
from pathlib import Path
from scripts.work15_research_shadow import make_report_handler
from scripts.work15_readonly_api import main
class Tests(unittest.TestCase):
 def test_readonly_handler_exists(self):
  h=make_report_handler(Path("unused.json"),"x"*64)
  self.assertTrue(hasattr(h,"do_GET"))
  self.assertFalse(hasattr(h,"do_POST"))
 def test_standalone_only_imports_existing_handler(self):
  from scripts import work15_readonly_api
  code=Path(work15_readonly_api.__file__).read_text()
  self.assertIn('("127.0.0.1",8771)',code)
  self.assertNotIn("research_cycle(",code)
  self.assertNotIn("predict(",code)
if __name__=="__main__":unittest.main()
