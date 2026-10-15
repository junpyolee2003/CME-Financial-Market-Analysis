"""Receive-only common Gold/Silver event normalization. Never sends notifications.

Public Telegram pages require explicit enablement; a disabled/error/old source is
UNKNOWN coverage. Importance and routing are taxonomy, never probability.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from html import unescape
import os
import re
from threading import RLock
from services.runtime.clocks import utc
from services.runtime.store import RuntimeStateStore

CHANNELS = ('financialjuice','WalterBloomberg','marketfeed','TheKobeissiLetter','investinglivenews')
LOCK = RLock()
ALIASES = {x.lower():x for x in CHANNELS}
ROUTES = {'NQ':r'\b(cpi|pce|payroll|fed|nasdaq|apple|microsoft|nvidia|treasury|inflation|rate)\b',
          'GC':r'\b(gold|fed|dollar|yield|inflation)\b','SI':r'\b(silver|dollar|china|manufacturing)\b',
          'CL':r'\b(oil|crude|opec|eia|iran)\b','NG':r'\b(natural gas|lng|weather|hurricane|storage)\b'}


def normalize(item, now=None):
    now = now or datetime.now(timezone.utc)
    raw_source = str(item.get('channel') or item.get('source') or '').lstrip('@')
    source = ALIASES.get(raw_source.lower())
    text = str(item.get('text') or item.get('raw_text') or item.get('content') or '').strip()
    published = utc(item.get('published_at') or item.get('timestamp') or item.get('date'))
    if source is None or not text or len(text)>10000 or published is None or published>now:
        raise ValueError('INVALID_NEWS_EVENT')
    # Exact normalized text only: conservatively avoid semantic false merges.
    canonical = re.sub(r'\s+', ' ', unescape(text).casefold()).strip()
    numbers = re.findall(r'[-+]?\d+(?:[.,]\d+)*\s*(?:%|bps?|bn|mn)?',canonical)
    assets = [a for a,pattern in ROUTES.items() if re.search(pattern,canonical)]
    event_id = sha256((source+'|'+published.isoformat()+'|'+canonical).encode()).hexdigest()[:24]
    return {'event_id':event_id,'text':text,'canonical':canonical,'numeric_tokens':numbers,'source':source,
            'published_at':published.isoformat(),'collected_at':now.isoformat(), 'source_links':[{'source':source,'published_at':published.isoformat()}],
            'affected_assets':assets,'importance':'HIGH' if re.search(r'\b(cpi|pce|fomc|payroll|breaking)\b',canonical) else 'CONTEXT',
            'importance_method':'UNVALIDATED_RULE_TAXONOMY','forecast_probability':None,'execution_permitted':False}


def ingest(items, store=None, now=None):
    store = store or RuntimeStateStore()
    now = now or datetime.now(timezone.utc)
    accepted, rejected = 0, 0
    with LOCK:
        rows = (store.read('news','EVENTS') or {}).get('events',[])
        for item in items:
            try:
                event = normalize(item,now)
            except (TypeError,ValueError):
                rejected += 1
                continue
            duplicate = next((r for r in rows if r['canonical']==event['canonical'] and abs((utc(r['published_at'])-utc(event['published_at'])).total_seconds())<=600),None)
            if duplicate is not None:
                if event['source_links'][0] not in duplicate['source_links']:
                    duplicate['source_links'].extend(event['source_links'])
            else:
                rows.append(event); accepted += 1
        rows.sort(key=lambda r:r['published_at'],reverse=True)
        store.write('news','EVENTS',{'events':rows[:500],'updated_at':now.isoformat()})
    return {'accepted':accepted,'rejected':rejected}


def parse_public_page(html, source):
    events=[]
    # Split by message wrapper so text and its own time cannot cross messages.
    for block in re.split(r'<div class="tgme_widget_message_wrap',html)[1:]:
        body=re.search(r'<div class="tgme_widget_message_text[^>]*>(.*?)</div>',block,re.S)
        stamp=re.search(r'<time[^>]*datetime="([^"]+)"',block)
        if body and stamp:
            text=unescape(re.sub('<[^>]+>',' ',body.group(1)))
            events.append({'source':source,'text':text,'published_at':stamp.group(1)})
    if not events:
        raise ValueError('PUBLIC_NEWS_PAGE_UNPARSEABLE')
    return events


def refresh(store=None, now=None):
    store=store or RuntimeStateStore();now=now or datetime.now(timezone.utc)
    if os.getenv('ENABLE_PUBLIC_NEWS_INGESTION','').lower()!='true':
        return {'status':'DISCONNECTED','reason':'PUBLIC_FEED_NOT_ENABLED','send_enabled':False}
    from services.calendar.sources import fetch
    def one(channel):
        try:
            events=parse_public_page(fetch('https://t.me/s/'+channel),channel)
            result=ingest(events,store,now)
            newest=max(utc(x['published_at']) for x in events)
            status='SUCCESS' if 0<=(now-newest).total_seconds()<=7200 else 'STALE'
            return {'source':channel,'status':status,'last_attempt':now.isoformat(),
                    'last_successful_update':now.isoformat(),'latest_publication':newest.isoformat(),**result}
        except Exception as exc:
            prior=store.read('news','SOURCE_'+channel) or {}
            return {**prior,'source':channel,'status':'FAILED','last_attempt':now.isoformat(),'error_type':type(exc).__name__}
    with ThreadPoolExecutor(max_workers=5) as pool:
        results=list(pool.map(one,CHANNELS))
    for r in results:store.write('news','SOURCE_'+r['source'],r)
    return {'status':'SUCCESS' if all(r['status']=='SUCCESS' for r in results) else 'PARTIAL_OR_FAILED','sources':results,'send_enabled':False}


def state(store=None, now=None):
    store=store or RuntimeStateStore();now=now or datetime.now(timezone.utc)
    sources=[store.read('news','SOURCE_'+s) or {'source':s,'status':'DISCONNECTED'} for s in CHANNELS]
    healthy=True
    for s in sources:
        t=utc(s.get('last_successful_update')); published=utc(s.get('latest_publication'))
        s['fresh']=s.get('status')=='SUCCESS' and t is not None and published is not None and 0<=(now-t).total_seconds()<=600 and 0<=(now-published).total_seconds()<=7200
        healthy=healthy and s['fresh']
    enabled=os.getenv('ENABLE_PUBLIC_NEWS_INGESTION','').lower()=='true'
    return {'status':'CURRENT_PUBLIC_AUXILIARY' if healthy and enabled else 'UNKNOWN_COVERAGE','sources':sources,
            'events':(store.read('news','EVENTS') or {}).get('events',[]), 'send_enabled':False,
            'live_subscription_verified':False,'forecast_probability':None,'execution_permitted':False,
            'limitations':['Public pages may omit or delay messages; no authenticated Telegram session is loaded.',
                            'Rule importance / asset routing is not a validated directional forecast.']}
