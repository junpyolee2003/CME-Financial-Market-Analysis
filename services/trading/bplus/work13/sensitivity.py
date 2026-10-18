"""Frozen-model latency perturbations: not new independent validation or retuning."""
from pathlib import Path
import json,warnings
import numpy as np,pandas as pd,joblib
from ..work12.data import load_news,align_news,asutc,sec
from ..work12.backtest import simulate,block_interval
from .data import prepare,macro_frame,dump
from .pipeline import FOLDS,score_signals,stats,TASKS
from .models import meta_features

def run(data,repo,out):
    warnings.filterwarnings('ignore');out=Path(out);m,d,x=prepare(data,repo,out);f=x[(x.index.minute%15==0)&(x.warm==True)&(x.index>=asutc('2023-01-01'))].copy()
    news,cov=load_news(Path(data)/'news/history');selection=json.loads((out/'selection.json').read_text());sel={(i['candidate_id'],i['fold']):i for i in selection}
    results=[];h=60;algo='lightgbm';mm=m[(m.index>=asutc(FOLDS[0][1]))&(m.index<asutc(FOLDS[-1][2]))]
    variants=[('news_lag0',0),('news_lag15',15),('news_lag30',30),('macro_extra7d',None)]
    for variant,lag in variants:
        xx=f.copy()
        if lag is not None:
            nf=align_news(news,xx.index,cov,lag=lag);num=nf[f.attrs['news_columns']].astype(float)
            num.loc[~nf.coverage_any,[c for c in num if c.startswith('news_')]]=np.nan
            for c in num:
                if c.startswith('news_') and c!='news_age':num[c]=np.sign(num[c])*np.log1p(num[c].abs())
                xx[c]=num[c]
            xx['archive_any']=nf.coverage_any;xx['document']=nf.document
            groups=['PN','PMN','H']
        else:
            mf,_=macro_frame(repo,xx.index,True,extra_days=7)
            for c in mf:xx[c]=mf[c]
            groups=['PM','PMN','R','H']
        signals={g+'_'+t:[] for g in groups for t in TASKS}
        for tag,start,end in FOLDS:
            target=xx[(xx.index>=asutc(start))&(xx.index<asutc(end))];base={}
            for g in ['P','PM','PN','PMN']:
                model=joblib.load(out/'models'/tag/f'{algo}_{g}_{h}_outer.joblib');base[g]=model.predict(target)
            r=base['PMN'].copy()
            for reg in range(4):
                path=out/'models'/tag/f'{algo}_R{reg}_{h}_outer.joblib'
                if path.exists():
                    p=joblib.load(path).predict(target);mask=target.regime_id.to_numpy()==reg;r[mask]=p[mask]
            base['R']=r;hm=joblib.load(out/'models'/tag/f'{algo}_H_{h}.joblib');dm=hm['daily'];z=d.reindex(pd.DatetimeIndex(target.daily_available_at))[dm['cols']]
            dp=np.clip(dm['model'].predict(dm['sc'].transform(dm['imp'].transform(z))),0,1)
            ho=np.c_[base['P'],base['PMN'],r,dp,target[['own_trend20','own_vol20','rth']].to_numpy()]
            hp=sum(hm['weights'][j]*base[g] for j,g in enumerate(['P','PMN','R']));hp[:,:2]=hm['hybrid'].predict(ho);base['H']=hp
            for group in groups:
                meta=joblib.load(out/'models'/tag/f'{algo}_{group}_{h}_meta.joblib');pred=np.c_[base[group],meta.predict(meta_features(base[group],target))]
                for task in TASKS:
                    it=sel[(f'{algo}_{group}_h{h}_{task}',tag)];sig=score_signals(pred,task,it['gate'],target,h);signals[group+'_'+task].append(sig)
        for key,parts in signals.items():
            group,task=key.split('_');sig=pd.concat(parts).sort_index();cid=f'{algo}_{group}_h{h}_{task}';sig.to_pickle(out/'sensitivity_signals'/f'{cid}_{variant}.pkl.gz')
            for cm in [1,2,4]:
                tr,eq,ex=simulate(mm,sig,cost=2.*cm);met,dd=stats(tr,eq,ex,mm)
                name=f'{cid}_{variant}_c{cm}';tr.to_csv(out/'sensitivity_trades'/(name+'.csv.gz'),index=False);dd.to_csv(out/'sensitivity_daily'/(name+'.csv.gz'))
                results.append({'variant':variant,'candidate_id':cid,'cost_multiplier':cm,**met,'thresholds':'FROZEN_MAIN_VALIDATION_SELECTION','model_weights':'FROZEN_MAIN_FOLD_ARTIFACTS','receipt':'ASSUMED_NOT_VERIFIED'})
        print('SENSITIVITY',variant,flush=True)
    pd.DataFrame(results).to_csv(out/'sensitivity.csv',index=False)

if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser();a.add_argument('--data',required=True);a.add_argument('--repo',required=True);a.add_argument('--out',required=True);v=a.parse_args()
    for n in ['sensitivity_trades','sensitivity_daily','sensitivity_signals']:(Path(v.out)/n).mkdir(exist_ok=True)
    run(v.data,v.repo,v.out)
