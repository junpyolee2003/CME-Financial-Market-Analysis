"""One-shot authenticated Gold feed -> existing Work15 SHADOW observation journal.

Explicit invocation only. No scheduler, no orders, no service restart. Cursor commits
only after Work15 confirms all observations have been stored. Tokens stay in env.
"""
import argparse,json,os,tempfile,urllib.request
from datetime import datetime,timezone
from pathlib import Path
from scripts.work15_gold_news_feed_pull import pull
from services.trading.bplus.work15.features import utc

FIELDS=('kind','channel','message_id','revision','published_at','received_at',
        'available_at','edited_at','text')

def run(base,state_file,api='http://127.0.0.1:8765',dry_run=False):
    gold=os.environ.get('WORK15_NEWS_FEED_TOKEN','')
    service=os.environ.get('WORK15_SERVICE_TOKEN','')
    if not gold or (not dry_run and not service):
        raise ValueError('REQUIRED_ENV_TOKENS_MISSING')
    if api!='http://127.0.0.1:8765':
        raise ValueError('ONLY_LOCAL_DEFAULT_WORK15_SHADOW_ALLOWED')
    path=Path(state_file).expanduser().resolve()
    state=json.loads(path.read_text()) if path.exists() else {}
    asof=datetime.now(timezone.utc).isoformat()
    rows,items=pull(base,gold,state.get('stored_at',''),state.get('item_id',''),asof)
    # Work15 Pydantic forbids Gold bridge's provenance and importance fields.
    accepted=[{key:row[key] for key in FIELDS if key in row and row[key] is not None} for row in rows]
    if dry_run:
        return {'status':'FEED_READ_ONLY','items':len(accepted),'cursor_advanced':False,'orders':0}
    for offset in range(0,len(accepted),100):
        page=accepted[offset:offset+100]
        data=json.dumps({'observations':page,'execution_permitted':False}).encode()
        req=urllib.request.Request(api+'/v1/observations',data=data,method='POST',
              headers={'Authorization':'Bearer '+service,'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=15) as response:
            reply=json.load(response)
        if reply.get('status')!='OBSERVATIONS_STORED' or len(reply.get('accepted',[]))!=len(page):
            raise RuntimeError('SHADOW_JOURNAL_DID_NOT_ACCEPT_ALL_NEWS')
    if items:
        last=items[-1]
        next_state={'stored_at':utc(last['storedAt']).isoformat(),'item_id':str(last['id'])}
        path.parent.mkdir(parents=True,exist_ok=True)
        fd,tmp=tempfile.mkstemp(prefix='.gold-news-',dir=path.parent)
        try:
            with os.fdopen(fd,'w',encoding='utf8') as handle:
                json.dump(next_state,handle);handle.flush();os.fsync(handle.fileno())
            os.replace(tmp,path)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    return {'status':'WORK15_SHADOW_NEWS_ACCEPTED','items':len(accepted),
        'has_more_possible':len(items)==200,'cursor_advanced':bool(items),
        'execution_permitted':False,'orders':0}

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--gold-url',required=True)
    p.add_argument('--state',required=True)
    p.add_argument('--dry-run',action='store_true')
    a=p.parse_args()
    print(json.dumps(run(a.gold_url,a.state,dry_run=a.dry_run),indent=2))
