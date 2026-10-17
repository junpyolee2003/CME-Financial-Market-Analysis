"""Capture four fixed public macro documents with new UTC receipt hashes."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.evidence.macro_receipts import capture_documents

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);a=p.parse_args()
    rows=capture_documents(a.out)
    print(json.dumps({'documents':len(rows),'http200':sum(r.get('http_status')==200 for r in rows),
      'historical_first_receipt_verified':False,'numeric_features':0,'execution_permitted':False}))
