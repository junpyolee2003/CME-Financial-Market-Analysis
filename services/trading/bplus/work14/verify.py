"""Fresh-process deterministic prediction, signal and full-ledger verification."""
from pathlib import Path
import json,argparse
import joblib,numpy as np,pandas as pd
from scipy.special import logit
from ..work12.data import asutc
from ..work12.pipeline import FOLDS
from ..work12.backtest import simulate
from ..work13.models import meta_features,Bundle
from ..work13.data import dump
from .research import CANDIDATES,VARIANTS,make_signal,labels_for,split

def verify(out,old):
    out=Path(out);old=Path(old);f=pd.read_pickle(out/'cache/focused.pkl');m=pd.read_pickle(out/'cache/minute.pkl');selection=json.loads((out/'selection.json').read_text());predrows=[];sigrows=[]
    for row in selection:
        if row['variant']=='selected':continue
        tag=row['fold'];cid=row['candidate_id'];v=row['variant'];group,h,task=next((g,h,t) for c,g,h,t in CANDIDATES if c==cid)
        a=np.load(out/'predictions'/tag/(cid+'_'+v+'.npz'));idx=pd.to_datetime(a['times'],unit='s',utc=True);idx.name=f.index.name;x=f.reindex(idx);x.attrs['vol_cut']=row['vol_cut']
        if v=='original':
            mo=joblib.load(old/'models'/tag/f'linear_{group}_{h}_outer.joblib');meta=joblib.load(old/'models'/tag/f'linear_{group}_{h}_meta.joblib');pt=mo.predict(x);p=np.c_[pt,meta.predict(meta_features(pt,x))]
        else:
            model=joblib.load(out/'models'/tag/(row['base_model_key']+'_outer.joblib'));pt=model.predict(x)
            if v.startswith('ev_'):
                aev=joblib.load(out/'models'/tag/(cid+'_'+v+'_ev.joblib'));z=meta_features(pt,x);raw=aev['prob'].predict(z)
                pwin=aev['platt'].predict_proba(logit(np.clip(raw,.001,.999)).reshape(-1,1))[:,1] if aev['platt'] is not None else np.repeat(aev['constant'],len(x))
                p=np.c_[pt,pwin,aev['ev'].predict(z),pwin*aev['win']+(1-pwin)*aev['loss']]
            else:
                meta=joblib.load(out/'models'/tag/(cid+'_'+v+'_meta.joblib'));p=np.c_[pt,meta.predict(meta_features(pt,x))]
        saved=np.load(out/'predictions'/tag/(cid+'_'+v+'.npz'))['pred'];err=float(np.max(np.abs(p-saved)))
        predrows.append(dict(fold=tag,candidate_id=cid,variant=v,rows=len(p),max_abs_difference=err,passed=bool(err<1e-10)))
        s=make_signal(p,x,h,task,v,row['gate']);s=s[s.index>=asutc(row['test_start'])]
        ss=pd.read_pickle(out/'fold_signals'/tag/(cid+'_'+v+'.pkl.gz'));pd.testing.assert_frame_equal(s,ss,check_freq=False)
        sigrows.append(dict(fold=tag,candidate_id=cid,variant=v,passed=True))
    pd.DataFrame(predrows).to_csv(out/'prediction_reproduction.csv',index=False);pd.DataFrame(sigrows).to_csv(out/'signal_reproduction.csv',index=False)
    assert all(r['passed'] for r in predrows)
    mm=m[(m.index>=asutc(FOLDS[0][1]))&(m.index<asutc(FOLDS[-1][2]))];rows=[]
    for cid,_,_,_ in CANDIDATES:
        for v in VARIANTS:
            key=cid+'__'+v;s=pd.read_pickle(out/'signals'/(key+'.pkl.gz'))
            for cm in [1,2,4]:
                tr,eq,ex=simulate(mm,s,cost=2.*cm);saved=pd.read_csv(out/'trades'/f'{key}_c{cm}.csv.gz')
                cols=['entry_i','exit_i','side','entry','exit','stop','target','gross_points','censor_penalty_points','cost_points','net_usd','reason_id','holding_seconds']
                assert len(saved)==len(tr)
                err=float(np.max(abs(tr[cols].to_numpy()-saved[cols].to_numpy()))) if len(tr) else 0.
                rows.append(dict(candidate_id=cid,variant=v,cost_multiplier=cm,trades=len(tr),max_ledger_difference=err,equity_identity_error=float(eq.iloc[-1]-100000-tr.net_usd.sum()),passed=bool(err==0)))
    pd.DataFrame(rows).to_csv(out/'backtest_reproduction.csv',index=False);assert all(r['passed'] and abs(r['equity_identity_error'])<1e-8 for r in rows)
    # Selected policy signals must equal validation winner, never test winner.
    for r in selection:
        if r['variant']!='selected':continue
        z=[q for q in selection if q['fold']==r['fold'] and q['candidate_id']==r['candidate_id'] and q['variant'] in ['ev_cal','ev_vol','ev_target','ev_half']]
        assert r['selected_variant']==max(z,key=lambda q:q['validation_utility'])['variant']
    dump(out/'reproduction.json',dict(prediction_groups=len(predrows),full_ledger_scenarios=len(rows),passed=True,max_prediction_difference=max(r['max_abs_difference'] for r in predrows),max_ledger_difference=max(r['max_ledger_difference'] for r in rows),INDEPENDENT_VALIDATED=False,APPROVED=False))

def refit(out):
    out=Path(out);f=pd.read_pickle(out/'cache/focused.pkl');m=pd.read_pickle(out/'cache/minute.pkl');rows=[]
    tag,start,end=FOLDS[-1]
    for cid,g,h,t in CANDIDATES:
        v='restricted_vintage';row=next(r for r in json.loads((out/'selection.json').read_text()) if r['candidate_id']==cid and r['variant']==v and r['fold']==tag);key=row['base_model_key'];fd=out/'models'/tag;mo=joblib.load(fd/(key+'_outer.joblib'));l=pd.read_pickle(out/'cache'/f'labels_{h}.pkl');tr,inner,oo,target,cut,ic=split(f,l,start,end)
        again=Bundle('linear',mo.columns).fit(tr,l.loc[tr.index]);expected=mo.predict(target.iloc[:128]);actual=again.predict(target.iloc[:128]);err=float(abs(expected-actual).max());assert err<1e-10
        rows.append(dict(candidate_id=cid,fold=tag,variant=v,train_rows=len(tr),prediction_rows=128,estimator_fit_calls=3,max_abs_difference=err,passed=True))
    pd.DataFrame(rows).to_csv(out/'fresh_training_reproduction.csv',index=False)
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('action',choices=['verify','refit']);a.add_argument('--out',default='work14');a.add_argument('--old',default='work13');v=a.parse_args()
    if v.action=='verify':verify(v.out,v.old)
    else:refit(v.out)
