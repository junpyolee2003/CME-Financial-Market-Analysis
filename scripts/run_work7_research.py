"""Actual saved LS inputs -> new BPlusEngine research route; no credentials/feed.

Every backtest prefix is exposed at/after the actual archive receipt, not passed
off as historical first-live PIT or current data. Gold is optional and isolated.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
from zipfile import ZipFile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.integration.ls_research import normalize_ls, five_minute_bars
from services.trading.bplus.integration.gold_feed import GoldFeed
from services.trading.bplus.w2.coordinator import ManagedRuntime
from services.trading.bplus.quant.contract import timestamp

PIN='539fdd59feee00bb34e98db4f1add60b659cc0aba427c7a2a44243a286291543'


def run(bundle,out,*,gold_export=None):
    src=Path(bundle);raw=src.read_bytes();checksum=hashlib.sha256(raw).hexdigest()
    if src.is_symlink() or checksum!=PIN:raise ValueError('PINNED_EXISTING_WORK3_BUNDLE_REQUIRED')
    with ZipFile(io.BytesIO(raw)) as archive:
        nested=archive.read('inputs/LS_NQ_MNQ_sanitized_evidence.zip')
    with ZipFile(io.BytesIO(nested)) as archive:
        exports=[json.loads(archive.read(n)) for n in archive.namelist()]
    exports={x['symbol']:x for x in exports if x.get('symbol') in ('NQZ26','MNQZ26')}
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    asof=max(timestamp(r['source_received_at_utc']) for x in exports.values() for r in x['records'])
    normalized={symbol:normalize_ls(x['records'],contract=symbol,asof=asof.isoformat()) for symbol,x in exports.items()}
    feed=GoldFeed();news_count=0
    if gold_export:
        try:
            p=Path(gold_export)
            if p.is_symlink() or not p.is_file() or p.stat().st_size>64*1024*1024:raise ValueError('BOUNDED_METADATA_FILE_REQUIRED')
            rows=[json.loads(line) for line in p.read_text().splitlines() if line.strip()]
            news_count=feed.ingest(rows)['added']
        except (ValueError,KeyError,OSError):feed._state('SOURCE_ERROR')
    news=feed.snapshot(asof.isoformat())
    bars=five_minute_bars(normalized['MNQZ26']['rows'],asof=asof.isoformat())
    runtime=ManagedRuntime(out/'research.sqlite3',role='RETROSPECTIVE',owner='work7-real-LS',
        now=asof,initialize=True,lease_seconds=3600,registry=[])
    calculations=[]
    for i in range(len(bars)):
        result=runtime.engine.research_cycle(asof,bars[:i+1],mode='BACKTEST',news=news)
        calculations.append({'bar_closed_at_utc':bars[i].close_time.isoformat(),
            'data_processed':result['DATA_HEALTH']['price_processed'],
            'price_calculated':result['STRATEGY_READINESS']['PRICE_TECHNICAL']['calculation_enabled'],
            'price_candidate_count':len(result['price_candidates']),
            'news_calculated':result['STRATEGY_READINESS']['PRICE_NEWS_CONFIRMATION']['calculation_enabled'],
            'state_hash':result['state_hash'],'execution_permitted':result['execution_permitted']})
    snap=runtime.broker.snapshot()
    assert not snap['orders'] and not snap['fills'] and snap['account_risk']['initial_equity']==100000
    assert hashlib.sha256(src.read_bytes()).hexdigest()==checksum
    result={'status':'PASS_TESTED','input_bundle_sha256':checksum,
        'recorded_at_utc':datetime.now(timezone.utc).isoformat(),'archive_visible_at_utc':asof.isoformat(),
        'normalization':{k:{'accepted':len(v['rows']),'quarantined':len(v['quarantined']),
            'input_hash':v['input_hash'],'output_hash':v['output_hash']} for k,v in normalized.items()},
        'five_minute_bars':len(bars),'price_calculations':sum(c['price_calculated'] for c in calculations),
        'price_hypotheses':sum(c['price_candidate_count'] for c in calculations),'calculations':calculations,
        'gold_metadata_rows':news_count,'news_state':news['state'],
        'first_live_receipt_verified':False,'independent_oos_verified':False,'profitability_verified':False,
        'raw_input_unchanged':True,'fake_orders':0,'fake_fills':0,'account_requests':0,'external_orders':0,
        'approved_models':0,'approved_strategies':0,'execution_permitted':False}
    (out/'receipt.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--bundle',required=True);p.add_argument('--out',required=True)
    p.add_argument('--gold-export');a=p.parse_args()
    r=run(a.bundle,a.out,gold_export=a.gold_export)
    print(json.dumps({k:v for k,v in r.items() if k!='calculations'}))
