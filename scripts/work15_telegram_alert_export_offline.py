"""Convert Telegram Desktop group export to OFFLINE Work15 news research JSONL.

This is a historical alert archive, not proof of collector original receipts.
Never submit these observations to the live Work15 journal or infer live coverage.
"""
import argparse,json,re
from datetime import datetime,timezone
from pathlib import Path
from zoneinfo import ZoneInfo

CHANNELS={'marketfeed':'marketfeed','financialjuice':'FinancialJuice','walterbloomberg':'WalterBloomberg',
          'thekobeissiletter':'TheKobeissiLetter','investinglivenews':'investinglivenews'}
LINK=re.compile(r'^https://t\\.me/([A-Za-z0-9_]+)/([1-9][0-9]*)$')
KST=ZoneInfo('Asia/Seoul')

def text_of(parts):
    return ''.join(x if isinstance(x,str) else x.get('text','') for x in parts)

def convert(message):
    if message.get('from')!='cme_silver_alert_bot' or message.get('type')!='message':return None
    parts=message.get('text')
    if not isinstance(parts,list):return None
    raw=text_of(parts)
    if '채널 상태' in raw or '(테스트)' in raw or raw.lstrip().startswith('/'):return None
    links=[x.get('href','') for x in parts if isinstance(x,dict) and x.get('type')=='text_link']
    matched=[LINK.fullmatch(x) for x in links]
    valid=[m for m in matched if m and m.group(1).lower() in CHANNELS]
    if len(valid)!=1:return None
    m=valid[0]
    channel=CHANNELS[m.group(1).lower()]
    msg_id=m.group(2)
    # Export group message date is the only independently grounded receipt.
    # Do not infer a separate original collector receipt from the alert latency.
    epoch=int(message['date_unixtime'])
    received=datetime.fromtimestamp(epoch,timezone.utc).isoformat()
    # Alert body contains the source headline and footer. Preserve it rather
    # than manufacturing a trustworthy original Telegram published timestamp.
    first=raw.find('\\n')
    if first<0:return None
    body=raw[first+1:]
    body=re.split(r'\\n(?:marketfeed|financialjuice|WalterBloomberg|investinglivenews|TheKobeissiLetter)\\s*[·\\u00b7]',body,maxsplit=1,flags=re.I)[0].strip()
    if not body or len(body)>16000:return None
    return {'kind':'news','channel':channel,'message_id':msg_id,
      'published_at':received,'received_at':received,'available_at':received,
      'text':body,'telegram_group_message_id':message['id'],
      'original_source_link':m.group(0),'revision':0,
      'provenance':'TELEGRAM_GROUP_EXPORT_ALERT_NOT_ORIGINAL_COLLECTOR_RECEIPT',
      'historical_original_receipt_attested':False,
      'execution_permitted':False,'offline_research_only':True}

def run(source,target):
    src=Path(source);dst=Path(target)
    if dst.exists():raise FileExistsError('OUTPUT_ALREADY_EXISTS')
    data=json.loads(src.read_text(encoding='utf-8'))
    rows=[];seen=set();skipped=0
    for msg in data['messages']:
        row=convert(msg)
        if row is None:skipped+=1;continue
        key=(row['channel'],row['message_id'])
        if key in seen:skipped+=1;continue
        seen.add(key);rows.append(row)
    rows.sort(key=lambda x:(x['available_at'],x['channel'],x['message_id']))
    dst.parent.mkdir(parents=True,exist_ok=True)
    with dst.open('x',encoding='utf-8') as f:
        for row in rows:f.write(json.dumps(row,ensure_ascii=False)+'\\n')
    return {'status':'OFFLINE_TELEGRAM_ALERT_ARCHIVE_CONVERTED','rows':len(rows),'skipped':skipped,
            'live_connected':False,'original_receipts_verified':False,'operational_journal_modified':False,
            'output':str(dst)}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--input',required=True);p.add_argument('--output',required=True)
    a=p.parse_args()
    print(json.dumps(run(a.input,a.output),ensure_ascii=False,indent=2))
