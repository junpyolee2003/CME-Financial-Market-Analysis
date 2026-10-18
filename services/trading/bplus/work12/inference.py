"""Load this run's trained artifacts and emit a versioned research proposal.

Read-only artifact inference; never connected to a broker or frozen Forward.
Price/daily feature documents are distinct, including TCN daily-vs-minute lags.
"""
from pathlib import Path
import hashlib,json
import numpy as np
import pandas as pd
import joblib
from . import VERSION
from .data import asutc
from .pipeline import gate_x,news_numeric,NAMES

def predict(root,family,kind,horizon,data,policy='P',threshold=None):
    root=Path(root);now=asutc(data['available_at']);bar=asutc(data['completed_bar_close'])
    if bar>now or asutc(data['daily_available_at'])>now:raise ValueError('FUTURE_FEATURE_CLOCK')
    if kind not in ('A','B','C')or policy not in ('P','F','D'):raise ValueError('UNKNOWN_RESEARCH_POLICY')
    price=pd.DataFrame([data['price_features']]);daily=pd.DataFrame([data['daily_features']])
    # No label fields are accepted as inference features.
    if any(k.startswith(('y','by','end','bend','risk_'))for k in price.columns):raise ValueError('LABEL_FIELD_IN_INFERENCE_INPUT')
    for k,v in data['daily_features'].items():
        if k.startswith('d_'):price[k]=v
    key=kind+str(horizon);used=[];threshold_source='EXPLICIT'
    selection=root.parent.parent/'selection'/root.name/(family+'.json')
    if threshold is None:
        if selection.exists():threshold=json.loads(selection.read_text())[key+'_'+policy]['threshold'];threshold_source='LAST_OUTER_VALIDATION_ONLY'
        else:threshold=.53;threshold_source='FIXED_RESEARCH_FALLBACK_NOT_SELECTED'
    def load(path):
        card=path.with_suffix('.json')
        if card.exists():
            meta=json.loads(card.read_text())
            for field in ('cutoff_exclusive','cutoff','asof','meta_labels_mature_before'):
                if field in meta and asutc(meta[field])>now:raise ValueError('MODEL_TRAINED_AFTER_DECISION_TIME')
        obj=joblib.load(path);used.append((path.name,hashlib.sha256(path.read_bytes()).hexdigest()));return obj
    def model(name,frame):
        path=root/(family+'_'+name+'.joblib');obj=load(path)
        missing=[c for c in obj.columns if c not in frame]
        if missing:raise ValueError('MISSING_FEATURE_SCHEMA:'+','.join(missing[:4]))
        return float(obj.predict(frame)[0])
    pick=True
    if kind=='A':p=model(key,price)
    elif kind=='B':p=model(key,daily);pick=False
    else:
        a=model('A30',price);b=model('B'+str(horizon),daily);path=root/(family+'_'+key+'_gate.joblib')
        g=load(path)
        pick=bool(g.predict(gate_x(np.array([a]),np.array([b]),price))[0]>=.5);p=a if pick else b
    combined=p;weight=0.;news_used=False
    news=data.get('news')
    if policy!='P'and news:
        if asutc(news['available_at'])>now:raise ValueError('FUTURE_NEWS')
        if (now-asutc(news['available_at'])).total_seconds()<=3600 and news.get('archive_or_receipt_available')is True:
            nf=pd.DataFrame([{k:news.get(k,0.)for k in NAMES}]);nf['document']=news.get('document','')
            nkey=('A30'if pick else'B'+str(horizon))if kind=='C'else key
            path=root/('news_'+nkey+'.joblib')
            if path.exists():
                nobj=load(path);npred=nobj.predict(news_numeric(nf,price),nf.document)
                adapter=load(root/(family+'_'+key+'_news_adapter.joblib'))
                if policy=='F':weight=float(adapter['fixed_weight'])
                elif adapter['gate']is not None:
                    weight=float(adapter['gate'].predict(gate_x(np.array([p]),npred,price,nf))[0])
                    weight*=float(np.clip(news.get('news_novelty',0)/max(news.get('news_count',1),1),0,1))/(1+float(news.get('news_age',0))/60)
                combined=(1-weight)*p+weight*float(npred[0]);news_used=weight>0
    if policy!='P'and weight<=1e-12:
        threshold=json.loads(selection.read_text())[key+'_P']['threshold']if selection.exists()else .53
        threshold_source='EXACT_PRICE_P_FALLBACK'
    direction=1 if combined>=threshold else-1 if combined<=1-threshold else 0
    if abs(p-.5)<.005 or np.sign(combined-.5)!=np.sign(p-.5):direction=0
    atr=float(price['atr'].iloc[0])if pick else float(daily['d_atr'].iloc[0])
    if not np.isfinite(atr)or atr<=0:raise ValueError('INVALID_RESEARCH_PROTECTION')
    payload={'version':VERSION,'model_version':hashlib.sha256(json.dumps(used,sort_keys=True).encode()).hexdigest(),
      'model_artifacts':used,'family':family,'model':kind,'horizon':horizon,'policy':policy,'contract':data['contract'],
      'bar_time':bar.isoformat(),'signal_generated_at':now.isoformat(),'available_at':now.isoformat(),
      'decision':{1:'LONG',-1:'SHORT',0:'HOLD'}[direction],'price_probability':p,'combined_probability':combined,
      'threshold':threshold,'threshold_source':threshold_source,'reasons':['PRICE_MODEL_SETUP'if direction else'BELOW_THRESHOLD_OR_PRICE_NEWS_CONFLICT'],
      'news_used':news_used,'news_weight':weight,'model_used':True,'selected_price_component':'A'if pick else'B',
      'entry_policy':'NEXT_OBSERVED_OPEN_AFTER_AVAILABILITY','stop_points':float(np.ceil(1.5*atr/.25)*.25),
      'target_points':float(np.floor(3*atr/.25)*.25),'hold_minutes':(horizon if kind=='A'else 30)if pick else 0,
      'hold_sessions':0 if pick else horizon,'research_risk_blockers':[],'execution_permitted':False,'performance_approved':False}
    if payload['stop_points']*2+4>1000:
        payload['decision']='HOLD';payload['research_risk_blockers'].append('ONE_CONTRACT_EXCEEDS_1000_USD_RESEARCH_RISK')
    if (now-bar).total_seconds()>60:
        payload['decision']='HOLD';payload['research_risk_blockers'].append('STALE_COMPLETED_PRICE_NO_NEW_OBSERVATION')
    rp=root/'daily_risk_heads.joblib'
    if kind in ('B','C')and rp.exists():
        cols,imputer,scaler,head=load(rp)
        values=np.maximum(0,head.predict(scaler.transform(imputer.transform(daily[cols])))[0])
        names=['risk_'+n+str(h)for h in (5,20)for n in ('vol','up','down')]
        payload['daily_risk_forecasts']=dict(zip(names,values.tolist()))
    payload['model_version']=hashlib.sha256(json.dumps(used,sort_keys=True).encode()).hexdigest()
    payload['risk_blockers']=payload['research_risk_blockers'];payload['approved_models']=0;payload['approved_strategies']=0
    payload['state_hash']=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
    return payload

def main():
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--artifacts',required=True);p.add_argument('--family',required=True);p.add_argument('--model',choices=['A','B','C'],required=True)
    p.add_argument('--horizon',type=int,required=True);p.add_argument('--policy',choices=['P','F','D'],default='P');p.add_argument('--input',required=True)
    a=p.parse_args();print(json.dumps(predict(a.artifacts,a.family,a.model,a.horizon,json.loads(Path(a.input).read_text()),a.policy),indent=2))

if __name__=='__main__':main()
