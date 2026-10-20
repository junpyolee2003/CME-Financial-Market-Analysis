"""Convert *actual* Gold Telethon channel envelopes to Work15 news observations.

No Telegram sign-in or brokerage/API access. The source envelope is produced by
Gold ingestion.worker.envelope: channelName, telegramMessageId, text,
publishedAt, receivedAt, messageUrl. Preserve receipt times.
"""
import argparse,json,re
from pathlib import Path
from services.trading.bplus.work15.features import utc,validate_observation

CHANNELS=('FinancialJuice','WalterBloomberg')

def convert(raw,asof):
    channel=raw.get('channelName')
    ident=raw.get('telegramMessageId')
    if channel not in CHANNELS or type(ident) is not int or ident<=0:
        raise ValueError('UNSUPPORTED_CHANNEL_OR_MESSAGE_ID')
    if raw.get('messageUrl')!=f'https://t.me/{channel}/{ident}':
        raise ValueError('ORIGINAL_MESSAGE_URL_MISMATCH')
    message=raw.get('text')
    if not isinstance(message,str) or not message.strip() or len(message)>16000:
        raise ValueError('ORIGINAL_NEWS_TEXT_REQUIRED')
    at=utc(asof);published=utc(raw['publishedAt']);received=utc(raw['receivedAt'])
    if published>received or received>at:raise ValueError('NEWS_RECEIPT_TIME_INVALID')
    row={'kind':'news','channel':channel,'message_id':str(ident),
      'text':message,'published_at':published.isoformat(),
      'received_at':received.isoformat(),'available_at':received.isoformat(),
      'source_url':raw['messageUrl'],'revision':0,
      'origin':'GOLD_TELETHON_RAW_CHANNEL_ENVELOPE',
      'ai_analysis_provided':False,
      'execution_permitted':False}
    validate_observation(row,at)
    return row

def run(source,target,asof):
    src=Path(source).expanduser().resolve();dst=Path(target).expanduser().resolve()
    if not src.is_file() or src.stat().st_size>64_000_000:raise ValueError('SOURCE_MISSING_OR_TOO_LARGE')
    if src==dst or dst.exists():raise FileExistsError('NEW_DISTINCT_OUTPUT_REQUIRED')
    rows=[];seen={}
    with src.open(encoding='utf-8') as handle:
        for i,line in enumerate(handle,1):
            if i>50000:raise ValueError('RECORD_LIMIT_EXCEEDED')
            if not line.strip():continue
            row=convert(json.loads(line),asof)
            key=(row['channel'],row['message_id'])
            if key in seen:
                if seen[key]!=row:raise ValueError('CONFLICTING_MESSAGE_DUPLICATE')
                continue
            seen[key]=row;rows.append(row)
    dst.parent.mkdir(parents=True,exist_ok=True)
    with dst.open('x',encoding='utf-8') as handle:
        for row in sorted(rows,key=lambda z:(z['available_at'],z['channel'],z['message_id'])):
            handle.write(json.dumps(row,ensure_ascii=False)+'\n')
    return {'status':'GOLD_TELETHON_NEWS_CONVERTED_RESEARCH_ONLY','messages':len(rows),
       'output':str(dst),'connected_to_live_upstream':False,
       'work13_14_news_feature_parity':False,'execution_permitted':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--gold-envelopes',required=True)
    p.add_argument('--out',required=True);p.add_argument('--asof',required=True)
    a=p.parse_args();print(json.dumps(run(a.gold_envelopes,a.out,a.asof),indent=2))
