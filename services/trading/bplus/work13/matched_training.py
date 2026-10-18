"""Same training rows + same test rows control; short archive history explicit."""
from pathlib import Path
import json,warnings
import numpy as np,pandas as pd
from ..work12.data import asutc,sec
from ..work12.backtest import simulate
from .data import prepare,dump
from .models import Meta,meta_features,save
from .pipeline import fit_unit,choose,score_signals,stats,TASKS

def run(data,repo,out):
    warnings.filterwarnings('ignore');out=Path(out);m,d,x=prepare(data,repo,out);f=x[(x.index.minute%15==0)&(x.warm==True)&(x.index>=asutc('2023-01-01'))];l=pd.read_pickle(out/'cache/labels_60.pkl')
    start=asutc('2025-07-01');end=asutc('2025-12-13');cut=start-pd.Timedelta(days=90)
    good=l.long_R.notna()&l.short_R.notna()&(l.end_sec<cut.timestamp())&(f.index<cut)&f.archive_both;tr=f[good].copy();innercut=tr.index.min()+(tr.index.max()-tr.index.min())*.55
    inner=tr[l.loc[tr.index].end_sec<innercut.timestamp()];oo=tr[tr.index>=innercut];target=f[(f.index>=cut)&(f.index<end)].copy();vm=target.index<start
    validation=m[(m.index>=cut)&(m.index<start)];test=m[(m.index>=start)&(m.index<end)];records=[];cards=[];select=[]
    dump(out/'audit/matched_train_scope.json',{'fold':'2025H2_ONLY','matched_train_rows':len(tr),'inner_train_rows':len(inner),'OOF_rows':len(oo),'fit_start':str(tr.index.min()),'fit_end':str(tr.index.max()),'reason_earlier_folds_not_trained':'NO_BOTH_CHANNEL_ARCHIVE_BEFORE_TRAINING_CUTOFF','not_generalizable':'Only about one month of common archive available before 2025H2 outer training cutoff; account resets to $100000 for controlled H2-only experiment, not part of full account.'})
    for group in ['P','PM','PN','PMN']:
        _,pi,_=fit_unit('lightgbm',group,60,inner,oo,oo,l,out/'matched_models'/f'{group}_inner.joblib',cards,'MATCHED_INNER')
        _,_,pt=fit_unit('lightgbm',group,60,tr,oo,target,l,out/'matched_models'/f'{group}_outer.joblib',cards,'MATCHED_OUTER')
        r=np.where(pi[:,2]>=.5,l.loc[oo.index].long_R,l.loc[oo.index].short_R);meta=Meta().fit(meta_features(pi,oo),(r>0).astype(int));pred=np.c_[pt,meta.predict(meta_features(pt,target))]
        save(meta,out/'matched_models'/f'{group}_meta.joblib',{'role':'MATCHED_OOF_META','rows':len(oo),'execution_permitted':False})
        for task in TASKS:
            gate,grid=choose(pred[vm],task,target[vm],validation,60);sig=score_signals(pred[~vm],task,gate,target[~vm],60)
            # Same causal test entry mask for every modality; validation calendar is also shared.
            sig.loc[~x.archive_both.reindex(sig.index).fillna(False),'side']=0
            select.append({'group':group,'task':task,'gate':gate,'validation_grid':grid})
            for cm in [1,2,4]:
                tt,eq,ex=simulate(test,sig,cost=2.*cm);met,dd=stats(tt,eq,ex,test)
                tt.to_csv(out/'matched_trades'/f'{group}_{task}_c{cm}.csv.gz',index=False)
                records.append({'group':group,'task':task,'cost_multiplier':cm,'cohort':'2025H2_MATCHED_TRAIN_AND_TEST','train_rows':len(tr),'OOF_rows':len(oo),'gate':gate,**met})
    pd.DataFrame(records).to_csv(out/'matched_training_ablation.csv',index=False);dump(out/'matched_training_selection.json',select);dump(out/'matched_training_fit_cards.json',cards)
    print('MATCHED_TRAIN_BACKTESTED',len(records),flush=True)
if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser();a.add_argument('--data',required=True);a.add_argument('--repo',required=True);a.add_argument('--out',required=True);v=a.parse_args()
    for n in ['matched_models','matched_trades']:(Path(v.out)/n).mkdir(exist_ok=True)
    run(v.data,v.repo,v.out)
