import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.evidence.work3_macro import nfp_facts,fomc_facts,snapshot_facts
from services.trading.bplus.evidence.work3_market import sha
from services.trading.bplus.evidence.asof import digest

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--official',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    root=Path(a.official);receipts=json.loads((root/'receipts.json').read_text());facts=[];unavailable=[]
    for r in receipts:
        if not (r['id'].startswith('NFP_') or r['id'].startswith('FOMC_') or r['id'].startswith('H15_')):continue
        if r.get('http_status')!=200:unavailable.append({'id':r['id'],'reason':'HTTP_'+str(r.get('http_status'))});continue
        file=root/r['id']/('NFP.public.html' if r['id'].startswith('NFP_') else 'document.html');raw=file.read_bytes()
        if sha(raw)!=r['body_sha256']:raise ValueError('OFFICIAL_DOCUMENT_HASH_MISMATCH')
        facts.extend((nfp_facts if r['id'].startswith('NFP_') else fomc_facts)(raw.decode('utf-8'),r))
    result={'version':'work3.macro.audit.v1','facts':facts,'fact_rows':len(facts),
      'strict_historical_snapshot':snapshot_facts(facts,'2026-10-16T21:00:00Z'),
      'september_publication_history':snapshot_facts(facts,'2026-09-05T00:00:00Z',mode='PUBLICATION_HISTORY_ONLY'),
      'october_publication_history':snapshot_facts(facts,'2026-10-03T00:00:00Z',mode='PUBLICATION_HISTORY_ONLY'),
      'unavailable':unavailable,'all_actual_receipts_are_oct17_recovery':True,'historical_system_pit_approved':False,
      'execution_permitted':False}
    result['report_hash']=digest(result)
    with Path(a.out).open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ('facts','september_publication_history','october_publication_history')},indent=2))
