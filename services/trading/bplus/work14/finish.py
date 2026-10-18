"""Evidence aggregation and source-independent report inputs, no model tuning."""
from pathlib import Path
import json,hashlib,platform,sys
import numpy as np,pandas as pd
from ..work12.backtest import block_interval,multiple_search_penalty,simulate
from ..work12.data import ET,asutc
from ..work13.data import dump
from ..work13.axis_all import vintage
from .research import CANDIDATES,VARIANTS

def pit_prefix(repo,out):
    rows=[]
    for p in sorted((Path(repo)/'data/raw/alfred').glob('*_all_releases.csv')):
        raw=pd.read_csv(p);full=vintage(raw)
        for day in ['2023-07-01','2024-01-01','2024-07-01','2025-01-01','2025-07-01']:
            # Source vintage_date strictly before day; next ET midnight rule.
            stop=pd.Timestamp(day,tz='UTC');prefix=raw[pd.to_datetime(raw.realtime_start,utc=True)<stop]
            a=full[full['at']<=stop];b=vintage(prefix)
            pd.testing.assert_frame_equal(a.reset_index(drop=True),b.reset_index(drop=True))
            rows.append(dict(source=p.name,cutoff=day,prefix_records=len(prefix),states=len(a),passed=True,future_rows_cannot_change_prefix=True))
    pd.DataFrame(rows).to_csv(Path(out)/'pit_prefix_reproduction.csv',index=False)

def fresh_reproduce(out):
    out=Path(out);z=pd.read_csv(out/'fourweek_fresh_account.csv');m=pd.read_pickle(out/'cache/minute.pkl');rows=[]
    # First, middle and last calendar window for each frozen policy/cost.
    for (cid,v,cm),g in z.groupby(['candidate_id','variant','cost_multiplier']):
        key=cid+'__'+v;sig=pd.read_pickle(out/'signals'/(key+'.pkl.gz'))
        for i in sorted(set([0,len(g)//2,len(g)-1])):
            r=g.iloc[i];w=r.start_week;start=pd.Timestamp(w).tz_localize(ET).tz_convert('UTC')-pd.Timedelta(hours=6);end=(pd.Timestamp(w)+pd.Timedelta(days=25,hours=18)).tz_localize(ET).tz_convert('UTC');mm=m[(m.index>=start)&(m.index<end)];ss=sig[(sig.index>=start)&(sig.index<end)]
            tr,eq,ex=simulate(mm,ss,cost=2.*cm);saved=pd.read_csv(out/'fresh_window_trades'/f'{key}_{w}_c{cm}.csv.gz');cols=['entry_i','exit_i','side','entry','exit','net_usd','cost_points','reason_id'];assert len(tr)==len(saved)
            err=float(abs(tr[cols].to_numpy()-saved[cols].to_numpy()).max()) if len(tr) else 0.
            assert err==0 and abs(tr.net_usd.sum()-r.net_usd)<1e-8
            rows.append(dict(candidate_id=cid,variant=v,cost_multiplier=int(cm),start_week=w,trades=len(tr),max_ledger_difference=err,passed=True))
    pd.DataFrame(rows).to_csv(out/'fresh_window_reproduction.csv',index=False)

def finish(out,repo):
    out=Path(out);z=pd.read_csv(out/'backtests.csv');ci=[]
    for _,r in z.iterrows():
        d=pd.read_csv(out/'daily'/f'{r.key}_c{r.cost_multiplier}.csv.gz',index_col=0).iloc[:,0]
        lo,hi=block_interval(d.to_numpy(),seed=141018,repeats=1200);ci.append(dict(candidate_id=r.candidate_id,variant=r.variant,cost_multiplier=r.cost_multiplier,daily5session_block_CI_low=lo,daily5session_block_CI_high=hi,search_adjusted_p=multiple_search_penalty(r.sharpe,len(d),30),search_scope='ONLY_CURRENT30POLICIES_NOT_TOTAL_WORK12_13_HISTORICAL_SEARCH'))
    pd.DataFrame(ci).to_csv(out/'uncertainty.csv',index=False)
    orig=z[z.variant=='original'];paired=z.merge(orig[['candidate_id','cost_multiplier','net_usd','trades']],on=['candidate_id','cost_multiplier'],suffixes=('','_work13'))
    paired['net_difference_vs_work13']=paired.net_usd-paired.net_usd_work13;paired['trade_difference_vs_work13']=paired.trades-paired.trades_work13
    paired.to_csv(out/'same_condition_comparison.csv',index=False)
    p=pd.read_csv(out/'random_side_placebo.csv');rr=[]
    for cid,g in p.groupby('candidate_id'):
        rr.append(dict(candidate_id=cid,repeats=len(g),actual_net=g.actual_original_net.iloc[0],random_side_mean=g.net_usd.mean(),random_side_p025=g.net_usd.quantile(.025),random_side_p975=g.net_usd.quantile(.975),monte_carlo_one_sided_p=(1+(g.net_usd>=g.actual_original_net.iloc[0]).sum())/(1+len(g)),multiple_search_corrected=False,independent=False,diagnostic_only=True))
    pd.DataFrame(rr).to_csv(out/'placebo_summary.csv',index=False)
    fw=pd.read_csv(out/'fourweek_fresh_account.csv');wr=[]
    for (cid,v,c),g in fw.groupby(['candidate_id','variant','cost_multiplier']):
        wr.append(dict(candidate_id=cid,variant=v,cost_multiplier=c,windows=len(g),mean_trades=g.trades.mean(),total8_fraction=g.total8_met.mean(),each_week2_fraction=g.all_weeks2_met.mean(),positive_fraction=(g.net_usd>0).mean(),mean_net=g.net_usd.mean(),median_net=g.net_usd.median(),p05_net=g.net_usd.quantile(.05),worst_net=g.net_usd.min(),best_net=g.net_usd.max(),max_minute_close_drawdown=g.max_drawdown_usd.max(),max_adverse_intraminute_drawdown=g.adverse_intraminute_drawdown_usd.max(),sample='OVERLAPPING4WEEK_FRESH_ACCOUNT_FIXED_WFO_SIGNALS'))
    pd.DataFrame(wr).to_csv(out/'fresh_account_summary.csv',index=False)
    roll=pd.read_csv(out/'fourweek_rolling.csv');autumn=roll[pd.to_datetime(roll.start_week).dt.month==10];autumn.to_csv(out/'fourweek_october_start.csv',index=False)
    pit_prefix(repo,out);fresh_reproduce(out)
    repro=json.loads((out/'reproduction.json').read_text());freshfit=pd.read_csv(out/'fresh_training_reproduction.csv');assert freshfit.passed.all()
    cards=[]
    for f in sorted((out/'models').rglob('*.joblib')):
        meta=json.loads(f.with_suffix('.json').read_text());cards.append(dict(path=str(f.relative_to(out)),bytes=f.stat().st_size,sha256=hashlib.sha256(f.read_bytes()).hexdigest(),**meta))
    dump(out/'MODEL_ARTIFACTS.json',cards)
    flags=dict(IMPLEMENTED=True,TRAINED=True,BACKTESTED=True,REPRODUCED=True,INDEPENDENT_VALIDATED=False,APPROVED=False)
    status=[]
    for c,_,_,_ in CANDIDATES:
        for v in VARIANTS:status.append(dict(candidate_id=c,variant=v,**flags,TRAINED_NEW=v not in ['original','selected'],model_role='REUSED_WORK13' if v=='original' else 'VALIDATION_SELECTED_REUSE' if v=='selected' else 'NEW_FIT_OR_SHARED_MATCHED_CONTROL',execution_permitted=False))
    pd.DataFrame(status).to_csv(out/'artifact_status.csv',index=False)
    dump(out/'summary.json',dict(status=flags,policies=len(CANDIDATES)*len(VARIANTS),main_cost_scenarios=len(z),new_saved_models=len(cards),recorded_estimator_fit_calls=sum(c.get('estimator_fit_calls',0) for c in cards),fresh_training_fit_calls=int(freshfit.estimator_fit_calls.sum()),fresh_account_scenarios=len(fw),random_side_scenarios=len(p),prediction_reproduction_groups=repro['prediction_groups'],full_ledger_reproduction_scenarios=repro['full_ledger_scenarios'],fresh_window_reproduction_scenarios=len(pd.read_csv(out/'fresh_window_reproduction.csv')),pit_prefix_checks=55,approved_strategies=0,independently_validated=0,orders=0,paid_deployments=0,competition='2026-10-19 to 2026-11-13',weekly_goal=2,forced_trades=0,**{'2025_holdout':False}))
    import importlib.metadata as md
    dump(out/'ENVIRONMENT.json',dict(python=sys.version,platform=platform.platform(),packages={k:md.version(k) for k in ['numpy','pandas','scipy','scikit-learn','numba','lightgbm','joblib','pytest','httpx']}))
if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser();a.add_argument('--out',default='work14');a.add_argument('--repo',default='repo');v=a.parse_args();finish(v.out,v.repo)
