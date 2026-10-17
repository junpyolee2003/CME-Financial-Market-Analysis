"""Existing authorized Gold export -> existing numeric/as-of/reaction code."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.evidence.work3_market import read_bundle,frame,sha
from services.trading.bplus.evidence.news_reactions import analyze
from services.trading.bplus.news_bridge.numeric import extract_gold_item
from scripts.export_gold_news_to_bridge import convert_events
from services.trading.bplus.evidence.asof import digest


def run(bundle,audit,out,*,asof,events_json=None,bridge_jsonl=None,source_class='AUTHORIZED_LOCAL_EXPORT_UNVERIFIED'):
    if events_json and bridge_jsonl:raise ValueError('ONE_AUTHORIZED_NEWS_EXPORT_REQUIRED')
    out=Path(out);out.mkdir(parents=True,exist_ok=False);objects,receipt=read_bundle(bundle,json.loads(Path(audit).read_text()))
    prices=frame(objects['MNQZ26']).to_dict('records');numeric=[];source_hash=None
    if bridge_jsonl:
        p=Path(bridge_jsonl)
        if p.is_symlink() or not p.is_file() or p.stat().st_size>64*1024*1024:raise ValueError('BOUNDED_AUTHORIZED_NEWS_FILE_REQUIRED')
        source_hash=sha(p.read_bytes())
    if events_json:
        p=Path(events_json)
        if p.is_symlink() or not p.is_file() or p.stat().st_size>64*1024*1024:raise ValueError('BOUNDED_AUTHORIZED_NEWS_FILE_REQUIRED')
        raw=p.read_bytes();source_hash=sha(raw);payload=json.loads(raw);rows=convert_events(payload,exported_at_utc=asof)
        events=payload['events'] if isinstance(payload,dict) else payload
        originals={(item['id'],sha(item['body'].encode())):item for event in events for item in event['items']}
        for r in rows:numeric.append(extract_gold_item(originals[(r['id'],r['bodyHash'])],r,asof=asof))
        bridge_jsonl=out/'private_bridge.jsonl'
        with bridge_jsonl.open('x') as f:
            for r in rows:f.write(json.dumps(r)+'\n')
        bridge_jsonl.chmod(0o600)
    reaction=analyze(bridge_jsonl,prices,asof=asof,source_class=source_class)
    result={'version':'work3.gold.real.input.adapter.v1','status':reaction['status'],
      'raw_export_sha256':source_hash,'source_market_zip_sha256':receipt['zip_sha256'],
      'price_rows':len(prices),'numeric_extractions':numeric,'reaction_audit':reaction,
      'raw_article_bodies_exported':False,'news_model_approved':False,'execution_permitted':False}
    result['receipt_hash']=digest(result);(out/'receipt.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--zip',required=True);p.add_argument('--audit',default='docs/competition2026/work3/ls_nq_mnq_sanitized_audit_2026-10-17.json');p.add_argument('--out',required=True)
    p.add_argument('--asof',required=True);p.add_argument('--events-json');p.add_argument('--bridge-jsonl');a=p.parse_args()
    r=run(a.zip,a.audit,a.out,asof=a.asof,events_json=a.events_json,bridge_jsonl=a.bridge_jsonl)
    print(json.dumps({'status':r['status'],'actual_news_rows':r['reaction_audit']['actual_news_rows'],'price_rows':r['price_rows'],'execution_permitted':False}))
