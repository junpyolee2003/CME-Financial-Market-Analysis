"""Fresh-process verification of every extra cost/cohort scenario."""
from pathlib import Path
import json,warnings
import numpy as np,pandas as pd,joblib
from ..work12.data import asutc
from ..work12.backtest import simulate
from .data import dump
from .models import meta_features
from .pipeline import FOLDS,score_signals,stats


def run(out):
    warnings.filterwarnings('ignore');out=Path(out);m=pd.read_pickle(out/'cache/minute.pkl');x=pd.read_pickle(out/'cache/frame.pkl');f=x[(x.index.minute%15==0)&(x.warm==True)&(x.index>=asutc('2023-01-01'))];mm=m[(m.index>=asutc(FOLDS[0][1]))&(m.index<asutc(FOLDS[-1][2]))];rows=[]
    def verify(kind,row,sig,minute,path):
        old=pd.read_csv(path);tr,eq,ex=simulate(minute,sig,cost=2.*row.cost_multiplier);met,_=stats(tr,eq,ex,minute)
        cols=['entry_i','exit_i','side','entry','exit','stop','target','gross_points','censor_penalty_points','cost_points','net_usd','reason_id']
        diff=float(np.max(np.abs(old[cols].to_numpy()-tr[cols].to_numpy()))) if len(old) else 0.
        assert len(tr)==row.trades and abs(met['net_usd']-row.net_usd)<1e-8 and diff<1e-8
        rows.append({'experiment':kind,'cost_multiplier':row.cost_multiplier,'trades':len(tr),'max_trade_difference':diff,'net_difference':met['net_usd']-row.net_usd,'REPRODUCED':True})
    for row in pd.read_csv(out/'sensitivity.csv').itertuples():
        sig=pd.read_pickle(out/'sensitivity_signals'/f'{row.candidate_id}_{row.variant}.pkl.gz');verify('sensitivity_'+row.variant,row,sig,mm,out/'sensitivity_trades'/f'{row.candidate_id}_{row.variant}_c{row.cost_multiplier}.csv.gz')
    for row in pd.read_csv(out/'all_axis_backtests.csv').itertuples():
        sig=pd.read_pickle(out/'all_axis_signals'/f'{row.task}.pkl.gz')
        if row.cohort=='archive_both':sig.loc[~x.archive_both.reindex(sig.index).fillna(False),'side']=0
        verify('all_axis_'+row.task+'_'+row.cohort,row,sig,mm,out/'all_axis_trades'/f'{row.task}_{row.cohort}_c{row.cost_multiplier}.csv.gz')
    sel=json.loads((out/'matched_training_selection.json').read_text());start=asutc('2025-07-01');end=asutc('2025-12-13');target=f[(f.index>=start)&(f.index<end)];tm=m[(m.index>=start)&(m.index<end)];pred={}
    for group in ['P','PM','PN','PMN']:
        base=joblib.load(out/'matched_models'/f'{group}_outer.joblib').predict(target);meta=joblib.load(out/'matched_models'/f'{group}_meta.joblib');pred[group]=np.c_[base,meta.predict(meta_features(base,target))]
    for row in pd.read_csv(out/'matched_training_ablation.csv').itertuples():
        gate=next(i['gate']for i in sel if i['group']==row.group and i['task']==row.task);sig=score_signals(pred[row.group],row.task,gate,target,60);sig.loc[~x.archive_both.reindex(sig.index).fillna(False),'side']=0
        verify('matched_'+row.group+'_'+row.task,row,sig,tm,out/'matched_trades'/f'{row.group}_{row.task}_c{row.cost_multiplier}.csv.gz')
    pd.DataFrame(rows).to_csv(out/'extra_backtest_reproduction.csv',index=False)
    # Reload all-source artifacts in this independent process as well.
    af=pd.read_pickle(out/'cache/axis_all_frame.pkl');ar=[]
    for tag,start,end in FOLDS:
        fd=out/'all_axis_folds'/tag;meta=json.loads((fd/'DONE.json').read_text());assert meta['train_label_end_sec']<meta['train_cutoff_sec'] and meta['inner_label_end_sec']<meta['inner_cutoff_sec']
        arr=np.load(fd/'predictions.npz');ix=pd.to_datetime(arr['times'][:64],unit='s',utc=True);xx=af.reindex(ix);bp=joblib.load(fd/'outer.joblib').predict(xx);mp=joblib.load(fd/'meta.joblib').predict(meta_features(bp,xx));diff=float(np.max(np.abs(np.c_[bp,mp]-arr['pred'][:64])));assert diff<1e-10;ar.append({'fold':tag,'max_abs_difference':diff,'REPRODUCED':True})
    pd.DataFrame(ar).to_csv(out/'all_axis_fresh_prediction_reproduction.csv',index=False)
    dump(out/'extra_reproduction.json',{'cost_scenarios':len(rows),'prediction_groups':len(ar),'max_trade_difference':max(r['max_trade_difference']for r in rows),'max_prediction_difference':max(r['max_abs_difference']for r in ar),'REPRODUCED':True,'INDEPENDENT_VALIDATED':False,'APPROVED':False})
    print('EXTRAS_REPRODUCED',len(rows),len(ar),flush=True)
if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser();a.add_argument('--out',required=True);v=a.parse_args();run(v.out)
