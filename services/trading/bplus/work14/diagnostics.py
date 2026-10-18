"""Prediction/calibration and opportunity selectivity; post-hoc reporting only."""
from pathlib import Path
import json,argparse
import numpy as np,pandas as pd
from sklearn.metrics import roc_auc_score,brier_score_loss
from ..work12.data import asutc
from ..work13.data import dump
from .research import CANDIDATES,VARIANTS,labels_for,returns_for,make_signal

def run(out):
    out=Path(out);f=pd.read_pickle(out/'cache/focused.pkl');m=pd.read_pickle(out/'cache/minute.pkl');selection=json.loads((out/'selection.json').read_text());rows=[];bins=[];uplift=[];usage=[]
    labels={}
    for cid,g,h,task in CANDIDATES:
        for style in ['base','half','target']:
            labels[h,style]=labels_for(m,f,h,style)
    for r in selection:
        v=r['variant'];cid=r['candidate_id'];tag=r['fold']
        if v=='selected':continue
        g,h,task=next((g,h,t) for c,g,h,t in CANDIDATES if c==cid);style='target' if v=='ev_target' else 'half' if v=='ev_half' else 'base'
        arr=np.load(out/'predictions'/tag/(cid+'_'+v+'.npz'));idx=pd.to_datetime(arr['times'],unit='s',utc=True);keep=idx>=asutc(r['test_start']);idx=idx[keep];p=arr['pred'][keep];x=f.reindex(idx);x.attrs['vol_cut']=r['vol_cut'];l=labels[h,style].reindex(idx)
        valid=l.long_R.notna()&l.short_R.notna();x=x[valid];p=p[valid];l=l[valid];side,ret=returns_for(p,l,task)
        pp=p[:,6];correct=(ret>0).astype(int);dy=l.direction.notna().to_numpy()
        rows.append(dict(candidate_id=cid,variant=v,fold=tag,decisions=len(p),direction_auc=float(roc_auc_score(l.direction[dy],p[dy,2])) if dy.sum()>5 and l.direction[dy].nunique()>1 else np.nan,trade_win_brier=float(brier_score_loss(correct,pp)),win_probability_mean=float(pp.mean()),observed_win_fraction=float(correct.mean()),net_R_mean=float(ret.mean()),ev_R_MAE=float(abs(p[:,7]-ret).mean()) if p.shape[1]>7 else np.nan,data_status='DEVELOPMENT_REUSED'))
        s=make_signal(p,x,h,task,v,r['gate']);take=s.side.to_numpy()!=0
        payoff1=ret*l.stop.to_numpy()*2;payoff4=payoff1-12
        uplift.append(dict(candidate_id=cid,variant=v,fold=tag,all_opportunities=len(ret),selected_opportunities=int(take.sum()),mean_all_net1_usd=float(payoff1.mean()),mean_selected_net1_usd=float(payoff1[take].mean()) if take.any() else np.nan,mean_all_net4_usd=float(payoff4.mean()),mean_selected_net4_usd=float(payoff4[take].mean()) if take.any() else np.nan,note='OVERLAPPING_BARRIER_OPPORTUNITIES_NOT_EXECUTED_PORTFOLIO_TRADES_DIAGNOSTIC_ONLY'))
        for i in range(10):
            mask=(pp>=i/10)&(pp<(i+1)/10 if i<9 else pp<=1)
            if mask.any():bins.append(dict(candidate_id=cid,variant=v,fold=tag,bin_low=i/10,count=int(mask.sum()),predicted=float(pp[mask].mean()),observed=float(correct[mask].mean())))
        if v in ['restricted_first','restricted_vintage','minute_only','top24']:
            import joblib
            mo=joblib.load(out/'models'/tag/(r['base_model_key']+'_outer.joblib'));tr=x # usage below uses actual training cutoff, not x test
            train=f[(f.index<asutc(r['test_start'])-pd.Timedelta(days=90))&(labels[h,style].end_sec<r['train_cutoff_sec'])&labels[h,style].long_R.notna()&labels[h,style].short_R.notna()]
            for col in mo.columns:
                if col.startswith('safe_'):usage.append(dict(candidate_id=cid,variant=v,fold=tag,feature=col,training_rows=len(train),training_nonmissing=int(train[col].notna().sum()),minimum_used_vintage_policy='NEXT_ET_DAY',verified_intraday_receipt=False))
    pd.DataFrame(rows).to_csv(out/'forecast_diagnostics.csv',index=False);pd.DataFrame(bins).to_csv(out/'probability_calibration.csv',index=False);pd.DataFrame(uplift).to_csv(out/'selection_uplift.csv',index=False);pd.DataFrame(usage).to_csv(out/'audit/pit_training_usage.csv',index=False)
    excluded=['DGS10','DGS2','VIXCLS','DTWEXBGS','T10YIE','BAMLH0A0HYM2','DFF','WALCL','VXNCLS','CFTC_NQ_209742']
    dump(out/'audit/PIT_POLICY.json',dict(removed_sources=excluded,removed_feature_count=40,retained_vintage_series=11,retained_feature_count=44,date_vintage_known=True,intraday_first_receipt_verified=False,latest_snapshot_repair_by_lag_claimed=False,release_calendar_latest_fields_used=False,retrospective_regime_labels_used=False,first_mode='First releases only, does not falsely insert later revisions',vintage_mode='All recorded versions update state only from their recorded vintage day; newest observation remains state even if older observations revised',availability='NEXT AMERICA/NEW_YORK MIDNIGHT AFTER VINTAGE DATE; conservative whole-day use, not official publication/receipt clock reconstruction',price_note='restricted controls original price features retained for isolation; minute_only and all EV variants also remove15 unverified supplier daily features',independent_validation=False))
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--out',default='work14');v=a.parse_args();run(v.out)
