import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.evidence.macro_receipts import audit_publications

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--capture',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    result=audit_publications(a.capture)
    with Path(a.out).open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps([{'source_id':r['source_id'],'published_at_utc':r['published_at_utc'],
      'received_at_utc':r.get('response_received_at_utc'),'vintage_id':r['vintage_id'],
      'historical_first_receipt_verified':False} for r in result],indent=2))
