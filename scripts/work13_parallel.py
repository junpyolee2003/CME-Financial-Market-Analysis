"""Independent chronological folds on bounded CPU subprocesses, then one replay."""
import os,sys,subprocess,json,argparse
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from services.trading.bplus.work13 import pipeline as p
from services.trading.bplus.work13.data import dump
import pandas as pd

def main():
    a=argparse.ArgumentParser();a.add_argument('--data',required=True);a.add_argument('--repo',required=True);a.add_argument('--out',required=True);a.add_argument('--workers',type=int,default=3);a.add_argument('--fold');v=a.parse_args()
    if v.fold:
        p.FOLDS=[f for f in p.FOLDS if f[0]==v.fold];os.environ['WORK13_WORKER']='1';p.train(v.data,v.repo,v.out);return
    out=Path(v.out)
    def run(fold):
        tag=fold[0]
        if (out/'folds'/tag/'DONE.json').exists():return
        cmd=[sys.executable,'-m','scripts.work13_parallel','--data',v.data,'--repo',v.repo,'--out',v.out,'--fold',tag]
        with (out/f'train_{tag}.log').open('w') as log:subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True)
        print('FOLD_DONE',tag,flush=True)
    with ThreadPoolExecutor(max_workers=v.workers) as ex:list(ex.map(run,p.FOLDS))
    cards=[];selection=[];metrics=[]
    for tag,_,_ in p.FOLDS:
        fd=out/'folds'/tag;cards+=json.loads((fd/'fit_cards.json').read_text());selection+=json.loads((fd/'fold_rows.json').read_text());metrics+=json.loads((fd/'metrics.json').read_text())
    dump(out/'fit_cards.json',cards);dump(out/'selection.json',selection);pd.DataFrame(metrics).to_csv(out/'forecast_metrics.csv',index=False)
    m,d,x=p.prepare(v.data,v.repo,out);f=x[(x.index.minute%15==0)&(x.warm==True)&(x.index>=p.asutc('2023-01-01'))]
    z=p.replay(out,m,x,f);base=z[(z.cohort=='full')&(z.cost_multiplier==1)]
    dump(out/'summary.json',{'status':p.flags(False),'candidate_count':int(base.candidate_id.nunique()),'backtest_rows':len(z),'full_positive_1x':int((base.net_usd>0).sum()),'full_positive_4x':int(((z.cohort=='full')&(z.cost_multiplier==4)&(z.net_usd>0)).sum()),'approved_strategies':0,'independent_validated':0,'no_trades_at_base':int((base.trades==0).sum()),'fit_cards_recorded':len(cards),'2025_holdout':False,'execution_permitted':False})

if __name__=='__main__':main()
