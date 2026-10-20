"""Read-only Gold Telegram NewsItem -> Work15 receipt-safe news observation bridge.

Input: locally exported Gold Prisma NewsItem JSONL, NOT a Telegram desktop export.
No Telegram login, database connections, HTTP submission or trading.
"""
import argparse,json
from pathlib import Path
import pandas as pd
from services.trading.bplus.work15.features import utc,validate_observation
CHANNELS={'WalterBloomberg','FinancialJuice'}

def convert(item,now):
    if item.get('sourceId') not in CHANNELS or item.get('telegramVerified') is not True:
        raise ValueError('SOURCE_OR_TELEGRAM_ATTESTATION_MISSING')
    ext=str(item.get('externalId',''))
    if not ext.isdigit() or int(ext)<=0:raise ValueError('TELEGRAM_MESSAGE_ID_INVALID')
    body=item.get('body') or item.get('headline')
    if not isinstance(body,str) or not body.strip() or len(body)>16000:
        raise ValueError('NEWS_TEXT_MISSING')
    published=utc(item['publishedAt']);received=utc(item['receivedAt'])
    stored=utc(item['storedAt'])
    classified=utc(item['classifiedAt'])
    # Pipeline consumption is not earlier than receipt and classification/storage.
    available=max(published,received,stored,classified)
    if available>utc(now):raise ValueError('FUTURE_OR_UNAVAILABLE_GOLD_NEWS')
    if published>received or received>stored or received>classified:
        raise ValueError('CONFLICTING_NEWS_RECEIPT_CHAIN')
    direction=item.get('direction')
    if item.get('importanceScore') is None or item.get('confidence') is None:
        raise ValueError('SCORING_MISSING')
    row={'kind':'news','channel':item['sourceId'],'message_id':ext,
         'published_at':published.isoformat(),'received_at':received.isoformat(),
         'available_at':available.isoformat(),'text':body,
         'importance_score':item['importanceScore'],'confidence':item['confidence'],
         'sentiment':item.get('sentiment'),'direction':direction,
         'gold_item_id':item.get('id'),'revision':0,
         'provenance':'GOLD_PRISMA_TELEGRAM_VERIFIED_EXPORTED_ITEM',
         'historical_original_receipt_attested':False,
         'execution_permitted':False}
    validate_observation(row,now)
    return row

def run(src,out,at):
    source=Path(src).expanduser().resolve()
    output=Path(out).expanduser().resolve()
    if source==output or output.exists():raise FileExistsError('OUTPUT_MUST_BE_NEW')
    now=utc(at)
    if source.stat().st_size>64_000_000:raise ValueError('EXPORT_TOO_LARGE')
    rows=[];seen=set();rejects={}
    with source.open(encoding='utf-8') as handle:
        for n,line in enumerate(handle,1):
            if n>50000:raise ValueError('TOO_MANY_ITEMS')
            if not line.strip():continue
            try:
                item=json.loads(line)
                row=convert(item,now)
                key=(row['channel'],row['message_id'])
                if key in seen:raise ValueError('DUPLICATE_MESSAGE')
                seen.add(key);rows.append(row)
            except (ValueError,TypeError,KeyError,json.JSONDecodeError) as e:
                key=type(e).__name__+':'+str(e)[:80]
                rejects[key]=rejects.get(key,0)+1
    if rejects:raise ValueError('FAIL_CLOSED_INVALID_GOLD_ROWS:'+json.dumps(rejects))
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open('x',encoding='utf-8') as f:
        for row in sorted(rows,key=lambda x:(x['available_at'],x['channel'],x['message_id'])):
            f.write(json.dumps(row,ensure_ascii=False)+'\n')
    return {'status':'GOLD_NEWS_WORK15_RESEARCH_BRIDGE_EXPORTED',
       'rows':len(rows),'source':'GOLD_EXPORTED_NEWSITEM_JSONL',
       'work15_research_observations':str(output),'live_telegram_feed_connected':False,
       'live_ai_feature_compatibility_verified':False,'execution_permitted':False}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--gold-newsitem-jsonl',required=True)
    p.add_argument('--out',required=True);p.add_argument('--asof',required=True)
    a=p.parse_args()
    print(json.dumps(run(a.gold_newsitem_jsonl,a.out,a.asof),indent=2))
