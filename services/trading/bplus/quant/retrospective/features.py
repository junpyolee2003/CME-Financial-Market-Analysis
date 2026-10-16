"""Vectorized causal indicators on actual MNQ, with per-gap/contract resets.

Uses existing B+ feature names/definitions; EMA seed is segment SMA, and pivot
confirmation is fixed at two later completed bars. No continuous-NQ alias.
"""
import math
from datetime import timedelta
import numpy as np
import pandas as pd
from . import VERSION,SCOPE
from .sources import AsOfArchive
from ...validation import content_hash

def seeded_ema(values,period):
    result=np.full(len(values),np.nan)
    if len(values)<period:return result
    result[period-1]=np.mean(values[:period]);a=2/(period+1)
    for i in range(period,len(values)):result[i]=a*values[i]+(1-a)*result[i-1]
    return result

def indicator_frame(frame,prefix):
    output=[]
    for segment,g in frame.groupby('segment_id',sort=True):
        g=g.copy().reset_index(drop=True);c=g.close;prev=c.shift();atr=pd.concat([g.high-g.low,(g.high-prev).abs(),(g.low-prev).abs()],axis=1).max(axis=1).rolling(14,min_periods=14).mean().clip(lower=.25)
        vals={'return1':c/prev-1,'realized_vol20':(c/prev-1).rolling(20).std(ddof=0),'atr14':atr,
              'volume_ratio20':g.volume/g.volume.rolling(20).mean().replace(0,np.nan)}
        mid=c.rolling(20).mean();std=c.rolling(20).std(ddof=0)
        vals['bb_position']=(c-(mid-2*std))/(4*std).replace(0,np.nan);vals['bb_width']=4*std/c
        line=seeded_ema(c.to_numpy(),12)-seeded_ema(c.to_numpy(),26);sig=np.full(len(g),np.nan)
        if len(g)>25:sig[25:]=seeded_ema(line[25:],9)
        vals['macd_atr']=(line-sig)/atr
        for p in (20,50,100,200):
            ma=c.rolling(p).mean();vals[f'ma{p}_distance_atr']=(c-ma)/atr;vals[f'ma{p}_slope_atr']=(ma-ma.shift())/atr
        pivot={'HIGH':[],'LOW':[]};fibs={r:np.full(len(g),np.nan) for r in (.236,.382,.5,.618,.786)};trends={k:np.full(len(g),np.nan) for k in pivot}
        for j in range(len(g)):
            if j>=4:
                i=j-2;window=g.iloc[j-4:j+1]
                if g.high.iloc[i]>max(window.high.iloc[[0,1,3,4]]):pivot['HIGH'].append((i,float(g.high.iloc[i])))
                if g.low.iloc[i]<min(window.low.iloc[[0,1,3,4]]):pivot['LOW'].append((i,float(g.low.iloc[i])))
            for kind in pivot:pivot[kind]=[(i,v) for i,v in pivot[kind] if i>=j-219]
            if pivot['HIGH'] and pivot['LOW']:
                hi=pivot['HIGH'][-1][1];lo=pivot['LOW'][-1][1]
                if hi>lo:
                    for ratio in fibs:fibs[ratio][j]=(c.iloc[j]-(hi-ratio*(hi-lo)))/atr.iloc[j]
            for kind in pivot:
                if len(pivot[kind])>=2:
                    (a,x),(b,y)=pivot[kind][-2:];level=y+(y-x)/(b-a)*(j-b);trends[kind][j]=(c.iloc[j]-level)/atr.iloc[j]
        vals.update({f'fib{r}_distance_atr':v for r,v in fibs.items()});vals.update({'trend_'+k+'_distance_atr':v for k,v in trends.items()})
        for name,value in vals.items():g[prefix+'.'+name]=value
        g['history_bars']=np.arange(1,len(g)+1);output.append(g)
    return pd.concat(output).sort_values('decision_time_utc').reset_index(drop=True) if output else pd.DataFrame()

def make_rows(frame5,frame15,records,dictionary,*,news_provider=None):
    f5=indicator_frame(frame5,'5m');f15=indicator_frame(frame15,'15m');features=[c for c in f5 if c.startswith('5m.')]
    f15cols=[c for c in f15 if c.startswith('15m.')]
    # Exact completed 15m contexts only, as-of within the SAME minute segment.
    by_segment={k:g.set_index('decision_time_utc') for k,g in f15.groupby('segment_id')};cursor=AsOfArchive(records,dictionary)
    target_map={}
    for _,g in f5.groupby('segment_id',sort=True):
        g=g.reset_index(drop=True)
        for i in range(len(g)-12):
            block=g.iloc[i:i+13]
            if any(pd.to_datetime(block.decision_time_utc,utc=True).diff().dropna()!=pd.Timedelta(minutes=5)):continue
            a=g.iloc[i];labels={}
            for h in (5,15,60):
                forward=g.iloc[i+1:i+1+h//5];e=float(a.close);last=forward.iloc[-1]
                labels[str(h)]={'return':float(last.close/e-1),'execution_return':float(last.close/e-1),'entry_price':e,
                               'adverse_long':max(0.,float(1-forward.low.min()/e)),'adverse_short':max(0.,float(forward.high.max()/e-1)),
                               'label_start_utc':a.decision_time_utc,'label_end_utc':last.decision_time_utc,'segment':int(a.segment_id),
                               'contract':a.contract,'scope':'MNQ_SINGLE_CONTRACT_CLOSE_TO_CLOSE_RETROSPECTIVE'}
            target_map[a.decision_time_utc]=labels
    rows=[]
    names=sorted(dictionary)
    for raw in f5.to_dict('records'):
        at=raw['decision_time_utc'];external=cursor.at(at)
        if at not in target_map or raw['history_bars']<35:continue
        values={n:None for n in names};provenance={}
        p={'observation_time':at,'published_at':None,'received_at':raw['received_at'],'available_at':at,'source':raw['source'],
           'source_hash':raw['source_hash'],'revision':raw['revision'],'transform_version':'mnq.segment.technical.v1',
           'availability_basis':raw['availability_basis'],'role':'RETROSPECTIVE_NOT_PIT_VERIFIED','status':raw['status'],
           'contract':raw['contract'],'segment':int(raw['segment_id'])}
        for name in features:
            v=raw[name]
            if pd.notna(v) and math.isfinite(v):values[name]=float(v);provenance[name]=p
        context=by_segment.get(raw['segment_id'])
        if context is not None:
            completed=context.loc[context.index<=at]
            if len(completed):
                last=completed.iloc[-1];pt={**p,'observation_time':last.name,'available_at':last.name,'received_at':last.received_at}
                for name in f15cols:
                    if pd.notna(last[name]) and math.isfinite(last[name]):values[name]=float(last[name]);provenance[name]=pt
        for name,r in external.items():values[name]=r['value'];provenance[name]=r
        if news_provider:
            ns=news_provider(at)
            for name,r in ns.items():values[name]=r['value'];provenance[name]=r
        snap={'version':VERSION,'decision_time_utc':at,'scope':SCOPE,'values':values,'missing_mask':{n:v is None for n,v in values.items()},
              'provenance':provenance,'all_requested_features_pit_verified':False,'execution_permitted':False}
        snap['feature_vector_hash']=content_hash(snap)
        rows.append({'decision_time_utc':at,'source_scope':SCOPE,'features':snap,'labels':target_map[at],
                     'session_date':raw['session_date'],'contract':raw['contract'],'segment_id':int(raw['segment_id']),
                     'clean21':bool(raw['clean21']),'liquidity_partition':raw['liquidity_partition'],'history_bars':int(raw['history_bars'])})
    coverage={n:sum(r['features']['values'][n] is not None for r in rows) for n in names}
    return rows,{'rows':len(rows),'clean21_rows':sum(r['clean21'] for r in rows),'coverage_by_feature':coverage,
                 'observed_features':sum(v>0 for v in coverage.values()),'unavailable_features':{n:'NO_ADMISSIBLE_ARCHIVED_VALUES_OR_INSUFFICIENT_COMPLETED_HISTORY' for n,v in coverage.items() if v==0},
                 'label_horizons_minutes':[5,15,60],'continuous_nq_created':False,'execution_permitted':False}
