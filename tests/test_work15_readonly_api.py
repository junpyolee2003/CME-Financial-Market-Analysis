import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from scripts.work15_readonly_api import make_report_handler

class Tests(unittest.TestCase):
 def test_handler_does_not_import_model_graph(self):
  import sys
  self.assertNotIn("scripts.work15_research_shadow",sys.modules)
  self.assertNotIn("services.trading.bplus.work12.backtest",sys.modules)
  self.assertTrue(hasattr(make_report_handler(Path("unused"),"x"*64),"do_GET"))
 def test_401_200_and_404_readonly(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/"report.json"
   path.write_text(json.dumps({"status":"WAITING_FOR_M15_WARMUP","execution_permitted":False}))
   server=ThreadingHTTPServer(("127.0.0.1",0),make_report_handler(path,"x"*64))
   t=threading.Thread(target=server.serve_forever,daemon=True)
   t.start()
   url=f"http://127.0.0.1:{server.server_port}/v1/research/summary"
   try:
    with self.assertRaises(HTTPError) as noauth:
     urlopen(url,timeout=3)
    self.assertEqual(noauth.exception.code,401)
    with urlopen(Request(url,headers={"Authorization":"Bearer "+"x"*64}),timeout=3) as r:
     self.assertEqual(r.status,200)
     self.assertIs(json.load(r)["execution_permitted"],False)
    with self.assertRaises(HTTPError) as badpath:
     urlopen(Request(url+"oops",headers={"Authorization":"Bearer "+"x"*64}),timeout=3)
    self.assertEqual(badpath.exception.code,404)
    with self.assertRaises(HTTPError) as post:
     urlopen(Request(url,data=b"{}",headers={"Authorization":"Bearer "+"x"*64}),timeout=3)
    self.assertEqual(post.exception.code,501)
   finally:
    server.shutdown()
    server.server_close()
    t.join(timeout=3)

if __name__=="__main__":unittest.main()
