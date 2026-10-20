"""Non-invasive Gold -> Work15 connection readiness audit on the existing VM.

No network calls, no credentials read or printed, no writes or orders.
"""
import json,os,sqlite3
from pathlib import Path

def run():
    # sudo changes HOME to /root; resolve the deployment owner's real home.
    base=Path(__file__).resolve().parents[1].parent/'.config/work15'
    # Only existence and variable NAMES, not secret contents.
    paths=[base/'gold-feed.env',base/'service.env']
    env={}
    for p in paths:
        names=set()
        if p.is_file():
            for line in p.read_text().splitlines():
                line=line.strip()
                if not line or line.startswith('#') or '=' not in line:continue
                names.add(line.split('=',1)[0].strip().removeprefix('export '))
        env[p.name]={'exists':p.is_file(),
            'gold_feed_url_configured': 'GOLD_NEWS_BASE_URL' in names,
            'work15_news_token_configured': 'WORK15_NEWS_FEED_TOKEN' in names,
            'work15_service_token_configured': 'WORK15_SERVICE_TOKEN' in names}
    db=Path('/var/lib/work15/work15_shadow.sqlite')
    counts={'bar':0,'news':0,'macro':0}
    if db.is_file():
        conn=sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True,timeout=4)
        try:
            for (payload,) in conn.execute("SELECT payload FROM entries WHERE key LIKE 'obs:%'"):
                kind=json.loads(payload).get('kind')
                if kind in counts:counts[kind]+=1
        finally:conn.close()
    feed_dir=base.parent/'mnq-research/gold-live-news'
    pages=list(feed_dir.glob('gold_news_page_*.jsonl')) if feed_dir.exists() else []
    return {'status':'GOLD_WORK15_VM_CONNECTION_READINESS',
       'config_names_only':env,
       'work15_recorded_observations':counts,
       'research_gold_pages':len(pages),
       'gold_api_deployed':'UNKNOWN_FROM_VM',
       'gold_api_token_matches_vm':'UNKNOWN_FROM_VM',
       'work15_news_journal_integration':False,
       'requires_live_deployment_endpoint_and_shared_token':True,
       'execution_permitted':False,
       'credentials_exposed':False}
if __name__=='__main__':print(json.dumps(run(),indent=2))
