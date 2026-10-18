from pathlib import Path
import pandas as pd,numpy as np,json
from .data import dump

def run(old,out):
    old=Path(old);out=Path(out)/'audit';out.mkdir(parents=True,exist_ok=True)
    leaderboard=pd.read_csv(old/'leaderboard.csv');exp=pd.read_csv(old/'experiments.csv');rows=[];reasons=[];segments=[]
    for cid in leaderboard.candidate_id:
        f=old/'trades'/(cid+'.csv.gz')
        if not f.exists():raise FileNotFoundError(f)
        t=pd.read_csv(f);gross=t.gross_points.sum()*2;pen=t.censor_penalty_points.sum()*2;cost=t.cost_points.sum()*2
        rows.append({'candidate_id':cid,'trades':len(t),'gross_usd':gross,'gap_penalty_usd':pen,'cost_usd':cost,'net_usd':t.net_usd.sum(),'pre_cost_after_gap_usd':gross-pen,'mean_gross_usd':gross/max(len(t),1),'mean_cost_usd':cost/max(len(t),1),'hard_lock_exits':int((t.reason=='HARD_LOSS').sum()),'net_identity_error':t.net_usd.sum()-(gross-pen-cost)})
        for reason,g in t.groupby('reason'):
            reasons.append({'candidate_id':cid,'reason':reason,'trades':len(g),'gross_usd':g.gross_points.sum()*2,'gap_penalty_usd':g.censor_penalty_points.sum()*2,'cost_usd':g.cost_points.sum()*2,'net_usd':g.net_usd.sum()})
        et=pd.to_datetime(t.entry_time,utc=True).dt.tz_convert('America/New_York')
        t['year']=et.dt.year;t['hour']=et.dt.hour
        for key in ['side','year','hour']:
            for k,g in t.groupby(key):segments.append({'candidate_id':cid,'dimension':key,'value':k,'trades':len(g),'gross_usd':g.gross_points.sum()*2,'gap_penalty_usd':g.censor_penalty_points.sum()*2,'net_usd':g.net_usd.sum()})
    a=pd.DataFrame(rows);a.to_csv(out/'work12_loss_decomposition.csv',index=False);pd.DataFrame(reasons).to_csv(out/'work12_exits.csv',index=False);pd.DataFrame(segments).to_csv(out/'work12_segments.csv',index=False)
    metrics=pd.read_csv(old/'forecast_metrics.csv');metrics.groupby(['family','model','policy']).agg(auc_mean=('auc','mean'),auc_min=('auc','min'),auc_max=('auc','max')).to_csv(out/'work12_direction.csv')
    for name in ['regimes.csv','hybrid_improvement.csv','cross_source_daily_check.csv','cross_source_quality.json','news_training_usage.csv','data_gap_loss_decomposition.csv']:
        (out/('work12_'+name)).write_bytes((old/name).read_bytes())
    dump(out/'work12_summary.json',{'strategies':len(a),'cost_rows':len(exp),'all_base_negative':bool((a.net_usd<0).all()),'gross_positive_strategies':int((a.gross_usd>0).sum()),'pre_cost_after_gap_positive':int((a.pre_cost_after_gap_usd>0).sum()),'median_trades':float(a.trades.median()),'hard_lock_strategies':int((a.hard_lock_exits>0).sum()),'max_identity_error':float(a.net_identity_error.abs().max()),'best':a.sort_values('net_usd',ascending=False).head(3).to_dict('records'),'aggregation_warning':'strategies highly overlapping; never sum all strategies into a portfolio','mean_auc_by_model':metrics.groupby('model').auc.mean().to_dict()})
    print('WORK12_AUDITED',len(a),flush=True)
