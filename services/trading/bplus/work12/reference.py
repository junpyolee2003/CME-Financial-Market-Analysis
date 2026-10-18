"""Frozen Work10 price-rule reference, replayed under explicitly shared research risk.

Vectorizes ONLY the same SMA-seeded EMA/ATR/BB quantities used by the untouched
library_candidates; original observe/combination functions retain confirmation.
It is a signal-rule baseline, not a claim to reproduce all native ledger fills.
"""
import numpy as np
import pandas as pd
from ...core import Bar
from ..signals import observe,ConfirmationPolicy
from ..strategy.engine import combine_candidates,CONFIRM
from ..validation import content_hash
from .backtest import simulate,summarize,daily_equity
from .data import ET,asutc

def seeded_ema(a,p):
    r=np.full(len(a),np.nan)
    if len(a)<p:return r
    r[p-1]=np.mean(a[:p]);alpha=2/(p+1)
    for i in range(p,len(a)):r[i]=alpha*a[i]+(1-alpha)*r[i-1]
    return r

def vector_candidates(b):
    if len(b)<35:return [[]for _ in range(len(b))]
    c=b.close.to_numpy();ma=b.close.rolling(20).mean().to_numpy();std=b.close.rolling(20).std(ddof=0).to_numpy()
    prev=b.close.shift();tr=pd.concat([b.high-b.low,(b.high-prev).abs(),(b.low-prev).abs()],axis=1).max(axis=1)
    atr=tr.rolling(14).mean().to_numpy();macd=seeded_ema(c,12)-seeded_ema(c,26)
    sig=np.r_[np.full(25,np.nan),seeded_ema(macd[25:],9)];hist=macd-sig
    hi=b.high.shift().rolling(20).max().to_numpy();lo=b.low.shift().rolling(20).min().to_numpy();result=[]
    for i in range(len(b)):
        row=[]
        if i>=34:
            direction='LONG'if c[i]>ma[i]else'SHORT'
            def add(f,s,l):row.append({'family':f,'side':s,'level':l,'atr':max(atr[i],.25),'stop_points':1.5*max(atr[i],.25),'target_points':3*max(atr[i],.25)})
            if c[i]>hi[i]:add('BREAKOUT','LONG',hi[i])
            if c[i]<lo[i]:add('BREAKOUT','SHORT',lo[i])
            if hist[i]*(1 if direction=='LONG'else-1)>0:add('TREND',direction,ma[i])
            if c[i-1]<ma[i]<c[i]:add('PULLBACK','LONG',ma[i])
            if c[i-1]>ma[i]>c[i]:add('PULLBACK','SHORT',ma[i])
            if c[i-1]<ma[i]-2*std[i]<c[i]:add('MEAN_REVERSION','LONG',ma[i]-2*std[i])
            if c[i-1]>ma[i]+2*std[i]>c[i]:add('MEAN_REVERSION','SHORT',ma[i]+2*std[i])
        result.append(row)
    return result

def work10_rule_signals(frame):
    groups=(frame.index.to_series().diff()!=pd.Timedelta(minutes=5)).cumsum();rows=[]
    for _,b in frame.groupby(groups):
        state={};cand=vector_candidates(b)
        for i,(at,r)in enumerate(b.iterrows()):
            if len({c['side']for c in cand[i]})>1:state={};continue
            confirmed=[];bar=Bar(at.to_pydatetime(),r.open,r.high,r.low,r.close,r.volume);avail=at+pd.Timedelta(seconds=1)
            for c in cand[i]:
                key=c['family'];prior=state.get(key)
                if prior and prior.get('side')!=c['side']:prior=None
                setup=prior['setup_id']if prior else 's10-'+content_hash({'family':key,'side':c['side'],'at':at.isoformat(),'level':c['level']})
                level=prior['level']if prior else c['level']
                q=observe(prior,bar,level,c['side'],c['atr'],ConfirmationPolicy('work10.'+key,CONFIRM[key]),setup,available_at_utc=avail.isoformat(),decision_time_utc=avail.to_pydatetime())
                if q['status']=='CONFIRMED':confirmed.append({**c,'signal_id':q['signal_id']});state.pop(key,None)
                elif q['status']=='CONFIRMING':state[key]=q
                else:state.pop(key,None)
            selected,_=combine_candidates(confirmed)
            if selected:rows.append({'at':at,'side':1 if selected['side']=='LONG'else-1,'stop':selected['stop_points'],'target':selected['target_points'],'minutes':15,'days':0,'available_at':avail})
    return pd.DataFrame(rows).set_index('at')if rows else pd.DataFrame(columns=['side','stop','target','minutes','days','available_at'])

def baselines(m,x,out,folds):
    from pathlib import Path
    out=Path(out);start=asutc(folds[0][1]);end=asutc(folds[-1][2]);replay=m[(m.index>=start)&(m.index<end)]
    xx=x[(x.index>=start)&(x.index<end)];v=xx[xx.warm==True].copy()
    sig=pd.DataFrame({'side':np.sign(v.ma_distance).astype(int),'stop':v.atr*1.5,'target':v.atr*3,'minutes':60,'days':0,'available_at':v.available_at},index=v.index)
    native=work10_rule_signals(xx);rows=[]
    for name,s in [('ATR_MA20_TREND',sig),('WORK10_PRICE_RULES_COMMON_EXECUTION',native)]:
        for cost in (1,2,4):
            tr,eq,e=simulate(replay,s,cost=2.*cost);r=summarize(tr,eq,e);r.update(baseline=name,cost_multiplier=cost);rows.append(r)
            if cost==1:tr.to_csv(out/'trades'/(name+'.csv.gz'),index=False,compression='gzip');daily_equity(eq).to_csv(out/'equity'/(name+'.csv.gz'),compression='gzip')
    # Explicit unconstrained exposure benchmark, not an ML strategy or risk-approved policy.
    gross=(replay.close.iloc[-1]-replay.open.iloc[0])*2
    for cost in (1,2,4):rows.extend([{'baseline':'BUY_HOLD_UNCONSTRAINED_CONTINUOUS_PROXY','cost_multiplier':cost,'trades':1,'net_usd':float(gross-4*cost),'return_pct':float((gross-4*cost)/1000)},
       {'baseline':'FLAT','cost_multiplier':cost,'trades':0,'net_usd':0.,'return_pct':0.}])
    pd.DataFrame(rows).to_csv(out/'baselines.csv',index=False)
    from .extras import elasticnet_baseline
    daily=pd.read_pickle(out/'cache/daily.pkl');elasticnet_baseline(m,x,daily,out)
    return rows
