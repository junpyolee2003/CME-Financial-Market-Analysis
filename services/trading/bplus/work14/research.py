"""Focused Work14 study. Immutable Work12 execution and Work13 model primitives.

All evaluated years are previously exposed DEVELOPMENT data. No deployment.
Run from repository parent with PYTHONPATH=repo python -m ...research prepare/train/replay.
"""
import os
os.environ.setdefault('OMP_NUM_THREADS','1')
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
from pathlib import Path
import argparse,json,hashlib,warnings,time
import numpy as np
import pandas as pd
import joblib
from scipy.special import logit
from sklearn.feature_selection import f_regression
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from ..work12.data import asutc,sec,ET
from ..work12.backtest import simulate
from ..work12.pipeline import FOLDS
from ..work13.data import dump,prepare as prepare13
from ..work13.models import Bundle,Meta,meta_features,save
from ..work13.labels import make,outcomes
from ..work13.pipeline import score_signals,choose,stats
from ..work13.axis_all import vintage

CANDIDATES=[('linear_PM_h240_meta','PM',240,'meta'),('linear_PM_h60_meta','PM',60,'meta'),('linear_P_h240_net','P',240,'net')]
BASE_SHA='51a3328c62e30beb534dd9f8b9de1d2af3f863a1'
VARIANTS=['original','restricted_first','restricted_vintage','minute_only','top24','ev_cal','ev_vol','ev_target','ev_half','selected']

def protocol(out):
    dump(Path(out)/'PROTOCOL.json',dict(version='work14.selective.v1',base_sha=BASE_SHA,
      candidates=CANDIDATES,variants=VARIANTS,competition_weeks=[['2026-10-19','2026-10-23'],['2026-10-26','2026-10-30'],['2026-11-02','2026-11-06'],['2026-11-09','2026-11-13']],
      weekly_goal=2,goal_is_not_forced=True,frequency_reward=0,folds=FOLDS,
      base_training='same Work13 55% chronological inner / mature OOF, 90d validation, five WFO folds',
      ev_training='first 60% of OOF mature labels train win-probability and netR; remaining 40% fits Platt calibration and payoff estimates; all before outer cutoff',
      macro_policy='11 ALFRED first-release or all-vintage states only, usable NEXT America/New_York calendar midnight; no snapshot, rule CFTC, latest release-calendar values; daily vintage evidence, NOT verified intraday receipts',
      improvement_prices='minute-derived only: remove ALL supplier d_ price features; restricted macro controls retain original price features for isolation',
      selection='baseline restricted controls use exact Work13 3 gates on base-cost validation; EV alternatives gate [0,.05,.10] netR extra margin beyond 4x modeled cost, maximize validation 4x netUSD-.25*MDD, HOLD if <=0; selected chooses ev_cal/ev_vol/ev_target/ev_half using same validation utility',
      feature_selection='top24 absolute f-stat of longR-shortR in INNER train only, reused for outer; no full-data ranking',
      exits='baseline stop1.5 ATR target3 ATR horizon h; ev_target target2.25 ATR; ev_half h/2; separate executable labels and trained base/meta for alternate exits',
      constraints='1 MNQ $2/point continuous NQ proxy; unchanged Work12 risk and quarterly blocks; costs roundtrip2/4/8 points; no actual orders',
      holdout='2023-2025 all DEVELOPMENT_REUSED; LS October2026 small sample already inspected, data QA only; independent validation impossible with available data',
      approved=0,execution_permitted=False,selection_after_test_forbidden=True))

def prepare(data,repo,out):
    out=Path(out);protocol(out)
    m,d,x=prepare13(data,repo,out)
    f=x[(x.index.minute%15==0)&(x.warm==True)&(x.index>=asutc('2023-01-01'))].copy()
    audit=[]
    for mode in ['first','vintage']:
        cols=[]
        for p in sorted((Path(repo)/'data/raw/alfred').glob('*_all_releases.csv')):
            name=p.stem.replace('_all_releases','')
            source=p if mode=='vintage' else p.with_name(name+'_first_release.csv')
            z=pd.read_csv(source)
            if mode=='vintage':
                a=vintage(z);a['v']=a.level;a['change']=a.release_change
                a['pct_change']=a.v.pct_change(fill_method=None).clip(-1,1)
                # vintage() marks date+1 UTC. Replace with next ET midnight.
                dates=a['at'].dt.tz_convert(None).dt.normalize()
                a['at']=dates.dt.tz_localize(ET).dt.tz_convert('UTC')
            else:
                a=pd.DataFrame({'obs':pd.to_datetime(z.date,utc=True),'v':pd.to_numeric(z.value,errors='coerce')})
                dates=pd.to_datetime(z.realtime_start)+pd.Timedelta(days=1)
                a['at']=dates.dt.tz_localize(ET).dt.tz_convert('UTC')
                a=a.dropna().sort_values(['at','obs']).drop_duplicates('at',keep='last')
                a=a[a.obs>=a.obs.cummax()].copy();a['change']=a.v.diff();a['pct_change']=a.v.pct_change(fill_method=None).clip(-1,1)
            a=a[['at','v','change','pct_change']].replace([np.inf,-np.inf],np.nan).sort_values('at').drop_duplicates('at',keep='last')
            j=pd.merge_asof(pd.DataFrame({'at':f.index}),a,on='at',direction='backward',tolerance=pd.Timedelta(days=120))
            pref='safe_'+mode+'_'+name
            for k in ['v','change','pct_change']:f[pref+'_'+k]=j[k].to_numpy();cols.append(pref+'_'+k)
            f[pref+'_missing']=f[pref+'_v'].isna().astype(float);cols.append(pref+'_missing')
            audit.append(dict(mode=mode,source=str(source.relative_to(repo)),rows=len(z),states=len(a),usable_rows=int(j.v.notna().sum()),sha256=hashlib.sha256(source.read_bytes()).hexdigest(),policy='DATE_VINTAGE_SAFE_NEXT_ET_DAY_NOT_INTRADAY_RECEIPT_CERTIFIED'))
        f.attrs[mode+'_columns']=cols
    f.attrs['minute_columns']=[c for c in f.attrs['price_columns'] if not c.startswith('d_')]
    f.to_pickle(out/'cache/focused.pkl');pd.DataFrame(audit).to_csv(out/'audit/pit_sources.csv',index=False)
    for h in [60,240]:make(m,f,h).to_pickle(out/'cache'/f'labels_{h}.pkl')
    print('FOCUSED_READY',len(f),{k:len(v) for k,v in f.attrs.items()},flush=True)

def labels_for(m,f,h,style):
    if style not in ['target','half']:return make(m,f,h)
    hh=h//2 if style=='half' else h
    target_factor=2.25 if style=='target' else 3.
    t=sec(m.index);av=sec(f.index)+1;ei=np.searchsorted(t,av);safe=np.minimum(ei,len(t)-1)
    ok=(ei<len(t))&(t[safe]-av<=60)&np.isfinite(f.atr)&(f.atr>0)
    stops=np.ceil(f.atr.to_numpy()*1.5*4)/4;targets=np.floor(f.atr.to_numpy()*target_factor*4)/4
    p,e,y=outcomes(t,*[m[c].to_numpy(float) for c in ['open','high','low','close']],m.unexpected_gap.to_numpy(bool),m.roll_window.to_numpy(bool),np.where(ok,ei,-1),stops,targets,hh)
    e=np.maximum(e,sec(f.index)+(hh+1)*60)
    return pd.DataFrame(dict(long_R=p[:,0],short_R=p[:,1],end_sec=e,direction=y,stop=stops,target=targets),index=f.index)

def split(f,l,start,end):
    start=asutc(start);end=asutc(end);cut=start-pd.Timedelta(days=90)
    tr=f[l.long_R.notna()&l.short_R.notna()&(l.end_sec<cut.timestamp())&(f.index<cut)]
    innercut=tr.index.min()+(tr.index.max()-tr.index.min())*.55
    inner=tr[l.loc[tr.index].end_sec<innercut.timestamp()];oo=tr[tr.index>=innercut]
    target=f[(f.index>=cut)&(f.index<end)]
    assert l.loc[tr.index].end_sec.max()<cut.timestamp()
    assert l.loc[inner.index].end_sec.max()<innercut.timestamp()
    return tr,inner,oo,target,cut,innercut

def selected_columns(inner,l,cols):
    z=SimpleImputer(keep_empty_features=True).fit_transform(inner[cols].replace([np.inf,-np.inf],np.nan))
    score=f_regression(z,(l.loc[inner.index].long_R-l.loc[inner.index].short_R).clip(-10,10).to_numpy())[0]
    order=np.argsort(-np.nan_to_num(score,nan=-1.),kind='stable')[:min(24,len(cols))]
    return [cols[i] for i in order]

def fit_base(inner,tr,oo,target,l,cols,fd,key,cut,innercut):
    mi=Bundle('linear',cols).fit(inner,l.loc[inner.index]);pi=mi.predict(oo)
    mo=Bundle('linear',cols).fit(tr,l.loc[tr.index]);pt=mo.predict(target)
    save(mi,fd/(key+'_inner.joblib'),dict(rows=len(inner),label_end=int(l.loc[inner.index].end_sec.max()),cutoff=str(innercut),features=cols,execution_permitted=False,estimator_fit_calls=3))
    save(mo,fd/(key+'_outer.joblib'),dict(rows=len(tr),label_end=int(l.loc[tr.index].end_sec.max()),cutoff=str(cut),features=cols,execution_permitted=False,estimator_fit_calls=3))
    return pi,pt

def returns_for(p,l,task):
    side=np.where(p[:,0]>=p[:,1],1,-1) if task=='net' else np.where(p[:,2]>=.5,1,-1)
    return side,np.where(side==1,l.long_R.to_numpy(),l.short_R.to_numpy())

def ev_fit(pi,pt,oo,target,l,task,fd,key):
    side,r=returns_for(pi,l.loc[oo.index],task)
    middle=oo.index.min()+(oo.index.max()-oo.index.min())*.6
    left=(l.loc[oo.index].end_sec<middle.timestamp()).to_numpy();right=(oo.index>=middle)
    assert left.sum()>30 and right.sum()>30
    features=meta_features(pi,oo);testfeatures=meta_features(pt,target)
    prob=Meta().fit(features[left],(r[left]>0).astype(int))
    ev=Meta().fit(features[left],r[left],True)
    raw=prob.predict(features[right]);yy=(r[right]>0).astype(int)
    platt=None
    if len(np.unique(yy))>1:platt=LogisticRegression(C=.1,max_iter=200,random_state=141018).fit(logit(np.clip(raw,.001,.999)).reshape(-1,1),yy)
    def calibrated(a):
        p=prob.predict(a)
        return platt.predict_proba(logit(np.clip(p,.001,.999)).reshape(-1,1))[:,1] if platt is not None else np.repeat(yy.mean(),len(a))
    # Calibration-tail payoff means are training data, never validation/test.
    rr=r[right];win=float(rr[rr>0].mean()) if (rr>0).any() else 0.;loss=float(rr[rr<=0].mean()) if (rr<=0).any() else 0.
    pp=calibrated(testfeatures);er=ev.predict(testfeatures);pay=pp*win+(1-pp)*loss
    volume=float(oo.own_vol20.quantile(.75))
    bundle=dict(prob=prob,ev=ev,platt=platt,constant=float(yy.mean()),win=win,loss=loss,volume=volume,task=task)
    save(bundle,fd/(key+'_ev.joblib'),dict(role='CHRONOLOGICAL_OOF_EV_PLATT',fit_rows=int(left.sum()),calibration_rows=int(right.sum()),model_label_end_sec=int(l.loc[oo.index[left]].end_sec.max()),calibration_start=str(middle),calibration_label_end_sec=int(l.loc[oo.index[right]].end_sec.max()),expected_win_R=win,expected_loss_R=loss,estimator_fit_calls=2+int(platt is not None),execution_permitted=False))
    return np.c_[pt,pp,er,pay]

def make_signal(p,frame,h,task,variant,gate):
    if variant in ['original','restricted_first','restricted_vintage','minute_only','top24']:
        return score_signals(p,task,gate,frame,h)
    side=np.where(p[:,0]>=p[:,1],1,-1) if task=='net' else np.where(p[:,2]>=.5,1,-1)
    stop=np.ceil(frame.atr.to_numpy()*1.5*4)/4
    # labels already include base cost2 points. Require both estimators to cover
    # another6 points: positive economic edge at modeled4x costs.
    margin=6./stop+gate
    if variant=='ev_vol':margin=margin+.05*(frame.own_vol20.to_numpy()>float(frame.attrs['vol_cut']))
    take=(p[:,7]>margin)&(p[:,8]>margin)&np.isfinite(stop)&(stop>0)
    hh=h//2 if variant=='ev_half' else h;tf=2.25 if variant=='ev_target' else 3.
    return pd.DataFrame(dict(side=np.where(take,side,0),stop=frame.atr.to_numpy()*1.5,target=frame.atr.to_numpy()*tf,minutes=hh,days=0,available_at=frame.index+pd.Timedelta(seconds=1)),index=frame.index)

def select_ev(p,target,m,h,task,variant):
    rows=[];best=0.;gate=1e6
    for g in [0.,.05,.10]:
        s=make_signal(p,target,h,task,variant,g);tr,eq,ex=simulate(m,s,cost=8.)
        utility=float(tr.net_usd.sum())-.25*ex['max_drawdown_usd']
        rows.append(dict(gate=g,utility=utility,trades=len(tr),net_usd=float(tr.net_usd.sum())))
        if utility>best:best=utility;gate=g
    return gate,rows,best

def train_fold(out,old,tag):
    warnings.filterwarnings('ignore');out=Path(out);old=Path(old)
    f=pd.read_pickle(out/'cache/focused.pkl');m=pd.read_pickle(out/'cache/minute.pkl')
    fold=next(z for z in FOLDS if z[0]==tag);_,start,end=fold;start=asutc(start)
    fd=out/'models'/tag;fd.mkdir(parents=True,exist_ok=True);records=[]
    for cid,group,h,task in CANDIDATES:
        cached={};rec=[]
        for variant in VARIANTS[:-1]:
            style='target' if variant=='ev_target' else 'half' if variant=='ev_half' else 'base'
            l=labels_for(m,f,h,style) if style!='base' else pd.read_pickle(out/'cache'/f'labels_{h}.pkl')
            tr,inner,oo,target,cut,innercut=split(f,l,start,end);vm=target.index<start
            mm=m[(m.index>=cut)&(m.index<start)]
            key=cid+'_'+variant
            if variant=='original':
                a=np.load(old/'folds'/tag/(cid.rsplit('_',1)[0]+'.npz'));idx=pd.to_datetime(a['times'],unit='s',utc=True)
                assert target.index.equals(idx)
                p=a['pred'];orig=next(r for r in json.loads((old/'selection.json').read_text()) if r['candidate_id']==cid and r['fold']==tag)
                gate=orig['gate'];grid=orig['validation_grid'];utility=max([g['utility'] for g in grid]+[0.])
            else:
                pc=f.attrs['price_columns'] if variant in ['restricted_first','restricted_vintage'] else f.attrs['minute_columns']
                mode='first' if variant=='restricted_first' else 'vintage'
                cols=pc+(f.attrs[mode+'_columns'] if group=='PM' else [])
                if variant=='top24':cols=selected_columns(inner,l,cols)
                cachekey=(tuple(cols),style)
                if cachekey not in cached:cached[cachekey]=fit_base(inner,tr,oo,target,l,cols,fd,key,cut,innercut)+(key,)
                pi,pt,modelkey=cached[cachekey]
                if variant.startswith('ev_'):
                    p=ev_fit(pi,pt,oo,target,l,task,fd,key)
                    target.attrs['vol_cut']=float(oo.own_vol20.quantile(.75))
                    gate,grid,utility=select_ev(p[vm],target[vm],mm,h,task,variant)
                else:
                    side,r=returns_for(pi,l.loc[oo.index],task)
                    meta=Meta().fit(meta_features(pi,oo),(r>0).astype(int))
                    p=np.c_[pt,meta.predict(meta_features(pt,target))]
                    save(meta,fd/(key+'_meta.joblib'),dict(role='WORK13_EQUIVALENT_OOF_META',rows=len(oo),estimator_fit_calls=int(meta.model is not None),execution_permitted=False))
                    gate,grid=choose(p[vm],task,target[vm],mm,h)
                    utility=max([g['utility'] for g in grid]+[0.])
            if variant=='original':modelkey='WORK13_FROZEN'
            elif 'vol_cut' not in target.attrs:target.attrs['vol_cut']=float(oo.own_vol20.quantile(.75))
            s=make_signal(p,target,h,task,variant,gate)
            row=dict(fold=tag,candidate_id=cid,variant=variant,gate=gate,validation_grid=grid,validation_utility=utility,base_model_key=modelkey,vol_cut=float(target.attrs.get('vol_cut',0)),train_rows=len(tr),inner_rows=len(inner),OOF_rows=len(oo),train_label_end_sec=int(l.loc[tr.index].end_sec.max()),train_cutoff_sec=int(cut.timestamp()),inner_label_end_sec=int(l.loc[inner.index].end_sec.max()),inner_cutoff_sec=int(innercut.timestamp()),test_start=str(start),test_end=str(asutc(end)),signal_count=int((s.loc[~vm,'side']!=0).sum()))
            records.append(row);rec.append(row)
            (out/'predictions'/tag).mkdir(parents=True,exist_ok=True)
            np.savez_compressed(out/'predictions'/tag/(key+'.npz'),times=sec(target.index),pred=p)
            (out/'fold_signals'/tag).mkdir(parents=True,exist_ok=True)
            s.loc[~vm].to_pickle(out/'fold_signals'/tag/(key+'.pkl.gz'))
            print('TRAINED',tag,key,'train',len(tr),'gate',gate,'testsignals',row['signal_count'],flush=True)
        options=[r for r in rec if r['variant'] in ['ev_cal','ev_vol','ev_target','ev_half']]
        winner=max(options,key=lambda r:r['validation_utility'])
        row={**winner,'variant':'selected','selected_variant':winner['variant']};records.append(row)
        s=pd.read_pickle(out/'fold_signals'/tag/(cid+'_'+winner['variant']+'.pkl.gz'))
        s.to_pickle(out/'fold_signals'/tag/(cid+'_selected.pkl.gz'))
    dump(fd/'selection.json',records);dump(fd/'DONE.json',dict(implemented=True,trained=True,time=time.time()))

def replay(out,old):
    out=Path(out);old=Path(old);m=pd.read_pickle(out/'cache/minute.pkl');f=pd.read_pickle(out/'cache/focused.pkl')
    mm=m[(m.index>=asutc(FOLDS[0][1]))&(m.index<asutc(FOLDS[-1][2]))]
    rows=[];reproduced=[];selection=[]
    for tag,_,_ in FOLDS:selection+=json.loads((out/'models'/tag/'selection.json').read_text())
    dump(out/'selection.json',selection)
    for cid,group,h,task in CANDIDATES:
        for variant in VARIANTS:
            key=cid+'__'+variant
            sig=pd.concat([pd.read_pickle(out/'fold_signals'/tag/(cid+'_'+variant+'.pkl.gz')) for tag,_,_ in FOLDS]).sort_index()
            (out/'signals').mkdir(exist_ok=True);sig.to_pickle(out/'signals'/(key+'.pkl.gz'))
            for cm in [1,2,4]:
                tr,eq,ex=simulate(mm,sig,cost=2.*cm);met,daily=stats(tr,eq,ex,mm)
                if len(tr):
                    tr['regime']=f.regime_id.reindex(pd.to_datetime(tr.entry_time,utc=True),method='ffill').to_numpy()
                for name in ['trades','daily']:(out/name).mkdir(exist_ok=True)
                tr.to_csv(out/'trades'/f'{key}_c{cm}.csv.gz',index=False)
                daily.to_csv(out/'daily'/f'{key}_c{cm}.csv.gz',header=['pnl_usd'])
                rows.append(dict(candidate_id=cid,variant=variant,key=key,cost_multiplier=cm,**met,INDEPENDENT_VALIDATED=False,APPROVED=False))
                if variant=='original':
                    z=pd.read_csv(old/'trades'/f'{cid}_full_c{cm}.csv.gz')
                    num=['entry_i','exit_i','side','entry','exit','stop','target','gross_points','censor_penalty_points','cost_points','net_usd','reason_id','holding_seconds']
                    err=float(np.max(np.abs(z[num].to_numpy()-tr[num].to_numpy()))) if len(tr) and len(z)==len(tr) else (0. if len(z)==len(tr)==0 else 1e99)
                    reproduced.append(dict(candidate_id=cid,cost_multiplier=cm,trades=len(tr),max_ledger_difference=err,passed=bool(err==0)))
                print('BACKTESTED',key,cm,len(tr),round(met['net_usd'],2),flush=True)
    pd.DataFrame(rows).to_csv(out/'backtests.csv',index=False);pd.DataFrame(reproduced).to_csv(out/'work13_control_reproduction.csv',index=False)
    assert all(r['passed'] for r in reproduced)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('action',choices=['prepare','train','replay']);ap.add_argument('--out',default='work14');ap.add_argument('--old',default='work13');ap.add_argument('--data',default='data12');ap.add_argument('--repo',default='repo');ap.add_argument('--fold');a=ap.parse_args()
    if a.action=='prepare':prepare(a.data,a.repo,a.out)
    elif a.action=='train':train_fold(a.out,a.old,a.fold)
    else:replay(a.out,a.old)
if __name__=='__main__':main()
