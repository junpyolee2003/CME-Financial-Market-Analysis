"""Fresh-process artifact reload, causal split checks and complete trade replay."""
from pathlib import Path
import json,hashlib,importlib.metadata,warnings
import numpy as np,pandas as pd,joblib
from ..work12.backtest import simulate
from ..work12.data import sec,asutc
from .data import prepare,dump
from .models import meta_features
from .pipeline import FOLDS,GROUPS,ALGOS,HORIZONS,stats,score_signals


def check(data,repo,out,shard=0,shards=1):
    warnings.filterwarnings('ignore');out=Path(out);m,d,x=prepare(data,repo,out)
    f=x[(x.index.minute%15==0)&(x.warm==True)&(x.index>=asutc('2023-01-01'))]
    records=[];metrics=pd.read_csv(out/'forecast_metrics.csv')
    assert (metrics.train_label_end_sec<metrics.train_cutoff_sec).all()
    assert (metrics.inner_label_end_sec<metrics.inner_cutoff_sec).all()
    for tag,start,end in (FOLDS if shard==0 else []):
        for h in HORIZONS:
            for algo in ALGOS:
                fd=out/'folds'/tag
                ref=np.load(fd/f'{algo}_P_h{h}_repro.npz');idx=pd.to_datetime(ref['times'],unit='s',utc=True);xx=f.reindex(idx)
                base={}
                for group in ['P','PM','PN','PMN','PMN_core']:
                    model=joblib.load(out/'models'/tag/f'{algo}_{group}_{h}_outer.joblib');base[group]=model.predict(xx)
                rr=base['PMN'].copy()
                for reg in range(4):
                    path=out/'models'/tag/f'{algo}_R{reg}_{h}_outer.joblib'
                    if path.exists():
                        p=joblib.load(path).predict(xx);mask=xx.regime_id.to_numpy()==reg;rr[mask]=p[mask]
                base['R']=rr
                hm=joblib.load(out/'models'/tag/f'{algo}_H_{h}.joblib');dm=hm['daily'];z=d.reindex(pd.DatetimeIndex(xx.daily_available_at))[dm['cols']]
                dp=np.clip(dm['model'].predict(dm['sc'].transform(dm['imp'].transform(z))),0,1)
                ho=np.c_[base['P'],base['PMN'],base['R'],dp,xx[['own_trend20','own_vol20','rth']].to_numpy()]
                hp=sum(hm['weights'][j]*base[g] for j,g in enumerate(['P','PMN','R']));hp[:,:2]=hm['hybrid'].predict(ho);base['H']=hp
                for group in GROUPS:
                    meta=joblib.load(out/'models'/tag/f'{algo}_{group}_{h}_meta.joblib');pred=np.c_[base[group],meta.predict(meta_features(base[group],xx))]
                    expected=np.load(fd/f'{algo}_{group}_h{h}_repro.npz')['pred'];err=float(np.max(np.abs(pred-expected)))
                    assert err<1e-10,(tag,algo,group,h,err)
                    records.append({'fold':tag,'algorithm':algo,'group':group,'horizon':h,'rows':len(idx),'max_abs_difference':err,'REPRODUCED':True})
    if records:pd.DataFrame(records).to_csv(out/'prediction_reproduction.csv',index=False)
    # Every candidate/cohort/cost is replayed from frozen signals in a fresh process.
    results=pd.read_csv(out/'backtests.csv').iloc[shard::shards];start=asutc(FOLDS[0][1]);end=asutc(FOLDS[-1][2]);mm=m[(m.index>=start)&(m.index<end)]
    replay=[]
    for row in results.itertuples():
        sig=pd.read_pickle(out/'signals'/(row.candidate_id+'.pkl.gz'))
        if row.cohort=='archive_both':sig.loc[~x.archive_both.reindex(sig.index).fillna(False),'side']=0
        tr,eq,ex=simulate(mm,sig,cost=2.*row.cost_multiplier)
        met,dd=stats(tr,eq,ex,mm)
        old=pd.read_csv(out/'trades'/f'{row.candidate_id}_{row.cohort}_c{row.cost_multiplier}.csv.gz')
        if len(old):
            cols=['entry_i','exit_i','side','entry','exit','stop','target','gross_points','censor_penalty_points','cost_points','net_usd','reason_id']
            diff=float(np.max(np.abs(old[cols].to_numpy()-tr[cols].to_numpy())))
        else:diff=0.
        assert len(tr)==row.trades and abs(met['net_usd']-row.net_usd)<1e-8 and diff<1e-8
        assert abs(met['equity_pnl_identity_error'])<1e-8
        replay.append({'candidate_id':row.candidate_id,'cohort':row.cohort,'cost_multiplier':row.cost_multiplier,'trades':len(tr),'net_difference':met['net_usd']-row.net_usd,'max_trade_field_difference':diff,'REPRODUCED':True})
    pd.DataFrame(replay).to_csv(out/('backtest_reproduction.csv' if shards==1 else f'backtest_reproduction_shard{shard}.csv'),index=False)
    # Reuse actual saved Work12 signal caches; compare restored base-cost ledger.
    oldproof=[]
    for cid in (['xgboost_A30_D_e15_s2','ridge_A15_F_e15_s2'] if shard==0 else []):
        p=Path(repo)/'signals'/(cid+'.pkl.gz')
        sig=pd.read_pickle(p);tr,eq,ex=simulate(mm,sig,cost=2.)
        old=pd.read_csv(Path(repo)/'trades'/(cid+'.csv.gz'))
        diff=tr.net_usd.sum()-old.net_usd.sum()
        oldproof.append({'candidate_id':cid,'replay_trades':len(tr),'original_trades':len(old),'net_difference_usd':float(diff),'REPRODUCED':bool(len(tr)==len(old) and abs(diff)<1e-8)})
    if shard==0:dump(out/'audit/work12_signal_reproduction.json',oldproof)
    packages={k:importlib.metadata.version(k) for k in ['numpy','pandas','scipy','scikit-learn','lightgbm','numba','joblib','xgboost','catboost','pytest']}
    if shard==0:dump(out/'environment.json',packages)
    if shards>1:
        print('REPRODUCTION_SHARD_DONE',shard,len(records),len(replay),flush=True);return
    summary=json.loads((out/'summary.json').read_text());summary['status']['REPRODUCED']=True;summary['prediction_reproduction_cases']=len(records);summary['backtest_reproduction_cases']=len(replay)
    dump(out/'summary.json',summary);dump(out/'reproduction.json',{'prediction_cases':len(records),'backtest_cases':len(replay),'prediction_max_abs_difference':max(r['max_abs_difference'] for r in records),'backtest_max_abs_difference':max(r['max_trade_field_difference'] for r in replay),'purge_checks_passed':True,'fresh_process':True,'INDEPENDENT_VALIDATED':False,'APPROVED':False})
    print('REPRODUCED',len(records),len(replay),flush=True)

if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser();a.add_argument('--data',required=True);a.add_argument('--repo',required=True);a.add_argument('--out',required=True);a.add_argument('--shard',type=int,default=0);a.add_argument('--shards',type=int,default=1);v=a.parse_args();check(v.data,v.repo,v.out,v.shard,v.shards)
