"""Causal eight-feature CFA-inspired hypothesis, not a reproduction of book returns."""
import copy,math
import numpy as np
import pandas as pd
from ..core_ml.portable import core_digest

FEATURE_VERSION='bplus.r1.cfa.v1'
NAMES=('cfa.tsmom15','cfa.tsmom60','cfa.risk_momentum15','cfa.risk_momentum60',
       'cfa.skew20','cfa.downside_vol20','cfa.abnormal_volume20','cfa.shock_z20')

def feature_frame(bars):
    result={}
    for _,g in bars.groupby('segment_id',sort=True):
        g=g.sort_values('decision_time_utc').copy();close=g.close.astype(float);ret=close/close.shift(1)-1
        vol=ret.rolling(20,min_periods=20).std(ddof=0).replace(0,np.nan)
        m15=close/close.shift(3)-1;m60=close/close.shift(12)-1
        vals=[m15,m60,m15/(vol*np.sqrt(3)),m60/(vol*np.sqrt(12)),ret.rolling(20,min_periods=20).skew(),
            ret.clip(upper=0).pow(2).rolling(20,min_periods=20).mean().pow(.5),
            g.volume/g.volume.shift(1).rolling(20,min_periods=20).mean().replace(0,np.nan),ret/vol.shift(1)]
        for i,r in enumerate(g.to_dict('records')):
            result[r['decision_time_utc']]={n:float(v.iloc[i]) if pd.notna(v.iloc[i]) and math.isfinite(v.iloc[i]) else None for n,v in zip(NAMES,vals)}
    return result

def augment(rows,bars):
    features=feature_frame(bars);out=[]
    for row in rows:
        r=copy.deepcopy(row);f=r['features'];f['version']=FEATURE_VERSION
        provenance=next((p for n,p in f['provenance'].items() if n.startswith('5m.')),None)
        if provenance is None:raise ValueError('ACTUAL_MNQ_PRICE_LINEAGE_REQUIRED')
        for n,v in features.get(r['decision_time_utc'],{n:None for n in NAMES}).items():
            f['values'][n]=v;f['missing_mask'][n]=v is None
            if v is not None:f['provenance'][n]={**provenance,'transform_version':FEATURE_VERSION,'feature_window_bars':20}
        f['feature_vector_hash']=core_digest({k:v for k,v in f.items() if k!='feature_vector_hash'});out.append(r)
    return out

def regime_stability(rows,plan):
    """Fixed observable MA/vol regimes; descriptive drift, never future labels."""
    index={r['decision_time_utc']:r for r in rows};output=[]
    for i,fold in enumerate(plan['folds']):
        for partition,key in [('TRAIN','train_times'),('DEVELOPMENT_WFO','eval_times')]:
            grouped={}
            for at in fold[key]:
                values=index[at]['features']['values'];ma=values.get('5m.ma20_distance_atr');vol=values.get('5m.realized_vol20')
                regime=('UP' if ma is not None and ma>=0 else 'DOWN' if ma is not None else 'UNKNOWN')+('HIGH_VOL' if vol is not None and vol>=.001 else 'LOW_VOL' if vol is not None else 'UNKNOWN_VOL')
                grouped.setdefault(regime,[]).append(values)
            for regime,vs in grouped.items():
                for n in NAMES:
                    valid=[v[n] for v in vs if v.get(n) is not None]
                    output.append({'fold':i,'partition':partition,'regime':regime,'feature':n,'rows':len(vs),'nonnull':len(valid),
                        'mean':float(np.mean(valid)) if valid else None,'std':float(np.std(valid)) if valid else None})
    return output
