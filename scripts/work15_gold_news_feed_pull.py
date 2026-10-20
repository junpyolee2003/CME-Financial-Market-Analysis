"""One-shot read-only Gold authenticated news feed -> Work15 validated observations.

Designed for later scheduler; no daemon, secrets in output, order calls or Work15 service mutations.
Requires explicit HTTPS URL and token through environment. Cursor and journal written atomically.
"""
import argparse,json,os,urllib.parse,urllib.request
from pathlib import Path
from scripts.work15_gold_telegram_news_bridge import convert
from services.trading.bplus.work15.features import utc

def pull(url,token,since,after_id,asof):
    parsed=urllib.parse.urlsplit(url)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('HTTPS_FEED_BASE_URL_REQUIRED')
    if len(token)<32:raise ValueError('MIN_32_BYTE_TOKEN_REQUIRED')
    qs=urllib.parse.urlencode({'since':since,'after_id':after_id}) if since else ''
    endpoint=url.rstrip('/')+'/api/internal/work15-news'+(('?'+qs) if qs else '')
    req=urllib.request.Request(endpoint,headers={'Authorization':'Bearer '+token,'Accept':'application/json'})
    with urllib.request.urlopen(req,timeout=12) as response:
        if response.status!=200:raise ValueError('FEED_NOT_OK')
        if int(response.headers.get('Content-Length','0'))>2_000_000:raise ValueError('FEED_TOO_LARGE')
        raw=response.read(2_000_001)
    if len(raw)>2_000_000:raise ValueError('FEED_TOO_LARGE')
    obj=json.loads(raw)
    if obj.get('schema')!='gold.work15.news.v1' or not isinstance(obj.get('items'),list) or len(obj['items'])>200:
        raise ValueError('UNEXPECTED_FEED_SCHEMA')
    observations=[convert(x,asof) for x in obj['items']]
    for prev,next_ in zip(obj['items'],obj['items'][1:]):
        a=(utc(prev['storedAt']),str(prev['id']))
        b=(utc(next_['storedAt']),str(next_['id']))
        if b<=a:raise ValueError('NON_MONOTONIC_FEED')
    return observations,obj['items']

def run(url,state_file,out_dir,at):
    token=os.environ.get('WORK15_NEWS_FEED_TOKEN','')
    state_path=Path(state_file).expanduser().resolve()
    output=Path(out_dir).expanduser().resolve()
    state=json.loads(state_path.read_text()) if state_path.exists() else {}
    since=state.get('stored_at','');after_id=state.get('item_id','')
    observations,items=pull(url,token,since,after_id,at)
    output.mkdir(parents=True,exist_ok=True)
    # Immutable distinct page, atomic state update after successfully saving the page.
    if items:
        last=items[-1]
        name='gold_news_page_'+str(utc(last['storedAt']).value)+'_'+str(len(items))+'.jsonl'
        target=output/name
        if target.exists():raise FileExistsError('IMMUTABLE_PAGE_ALREADY_EXISTS')
        blob=''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in observations)
        with target.open('x',encoding='utf-8') as handle:
            handle.write(blob);handle.flush();os.fsync(handle.fileno())
        nxt={'stored_at':utc(last['storedAt']).isoformat(),'item_id':str(last['id'])}
        temp=state_path.with_name(state_path.name+'.tmp')
        if temp.exists():raise FileExistsError('STATE_TEMP_EXISTS')
        state_path.parent.mkdir(parents=True,exist_ok=True)
        with temp.open('x',encoding='utf-8') as handle:
            json.dump(nxt,handle);handle.flush();os.fsync(handle.fileno())
        os.replace(temp,state_path)
    return {'status':'GOLD_NEWS_PAGE_SAVED_RESEARCH_ONLY','items':len(items),
       'more_pages_possible':len(items)==200,'feed_url_host':urllib.parse.urlsplit(url).hostname,
       'order_execution_enabled':False,'model_inference_enabled':False}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--url',required=True)
    p.add_argument('--state',required=True);p.add_argument('--out',required=True)
    p.add_argument('--asof',required=True)
    a=p.parse_args()
    print(json.dumps(run(a.url,a.state,a.out,a.asof),indent=2))
