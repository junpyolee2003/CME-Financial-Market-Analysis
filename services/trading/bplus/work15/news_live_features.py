"""Work12-compatible receipt-causal news features for Work15 research snapshots.

Uses ORIGINAL Work12 lexical vocabulary; Gold's scores are carried as metadata
but NEVER substituted for trained Work13/14 news input columns.
"""
import hashlib,re
import pandas as pd
from services.trading.bplus.work12.data import WORDS
from services.trading.bplus.work15.features import utc,validate_observation

SOURCE=('FinancialJuice','WalterBloomberg')
SUM=('fed','inflation','jobs','tech','risk','tone','novelty','importance','source_fj')
COLUMNS=['news_'+n for n in SUM]+['news_count','news_count15','news_age','coverage_fj','coverage_wb','coverage_any','coverage_both','document']

def make_news_features(observations,decision_at):
    at=utc(decision_at)
    rows=[];seen={}
    for item in observations:
        if item.get('kind')!='news':continue
        key,validated=validate_observation(item,at)
        if key in seen:
            if seen[key]!=validated:raise ValueError('CONFLICTING_NEWS_REVISION')
            continue
        seen[key]=validated
        if item['channel'] not in SOURCE:continue
        # If already published but received later, only receipt-safe availability counts.
        if utc(item['available_at'])>at:continue
        rows.append(item)
    rows.sort(key=lambda z:(utc(z['available_at']),z['channel'],str(z['message_id'])))
    last_seen={};features=[]
    for z in rows:
        text=z.get('text')
        if not isinstance(text,str):raise ValueError('MISSING_ORIGINAL_NEWS_TEXT')
        normal=re.sub(r'\s+',' ',re.sub(r'https?://\S+|@\w+|\|fj','',text.lower())).strip()
        key=hashlib.sha256(normal.encode()).hexdigest()
        when=utc(z['available_at'])
        previous=last_seen.get(key)
        novelty=1. if previous is None or when-previous>pd.Timedelta(days=7) else .1
        last_seen[key]=when
        scores={k:float(bool(re.search(pat,text,flags=re.I))) for k,pat in WORDS.items()}
        scores['tone']=scores['up']-scores['down']
        scores['importance']=1+2*max(scores[k] for k in ('fed','inflation','jobs'))+max(scores['tech'],scores['risk'])
        scores['novelty']=novelty
        scores['source_fj']=float(z['channel']=='FinancialJuice')
        features.append((when,z,scores))
    # Work12 rounds safe availability to next 5-minute bucket, then aggregates trailing 12 buckets.
    # The input snapshot is one completed 15-minute boundary.
    bucket=at.floor('5min')
    def within(when,minutes):
        b=when.ceil('5min')
        return bucket-pd.Timedelta(minutes=minutes-5)<=b<=bucket
    recent=[(w,z,s) for w,z,s in features if within(w,60)]
    short=[(w,z,s) for w,z,s in features if within(w,15)]
    out={'news_'+k:sum(s[k] for _,_,s in recent) for k in SUM}
    out['news_count']=float(len(recent));out['news_count15']=float(len(short))
    if features:
        w,z,_=features[-1]
        age=(at-w).total_seconds()/60
        out['news_age']=max(0.,min(1440.,age))
        out['document']=z['text'][:1600] if age<=60 else ''
    else:out['news_age']=1440.;out['document']=''
    for channel,name in [('FinancialJuice','coverage_fj'),('WalterBloomberg','coverage_wb')]:
        out[name]=any(z['channel']==channel and at-w<=pd.Timedelta(days=1) for w,z,_ in features)
    out['coverage_any']=out['coverage_fj'] or out['coverage_wb']
    out['coverage_both']=out['coverage_fj'] and out['coverage_wb']
    out['archive_any']=out['coverage_any'];out['archive_both']=out['coverage_both']
    out['coverage_state']='LIVE_RECENT_EVENT' if out['news_count'] else 'COLLECTION_UNKNOWN'
    out['news_receipt_causal']=True
    out['gold_scoring_used_as_model_features']=False
    return out
