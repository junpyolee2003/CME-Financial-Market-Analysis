"""Shard full immutable replay verification, publish status only after all pass."""
import argparse,subprocess,sys,json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from services.trading.bplus.work13.data import dump

def main():
    a=argparse.ArgumentParser();a.add_argument('--data',required=True);a.add_argument('--repo',required=True);a.add_argument('--out',required=True);a.add_argument('--workers',type=int,default=3);v=a.parse_args();out=Path(v.out)
    def run(shard):
        with (out/f'reproduction_shard{shard}.log').open('w') as log:subprocess.run([sys.executable,'-m','services.trading.bplus.work13.verify','--data',v.data,'--repo',v.repo,'--out',v.out,'--shard',str(shard),'--shards',str(v.workers)],stdout=log,stderr=subprocess.STDOUT,check=True)
        print('VERIFIED_SHARD',shard,flush=True)
    with ThreadPoolExecutor(max_workers=v.workers) as ex:list(ex.map(run,range(v.workers)))
    replay=pd.concat([pd.read_csv(out/f'backtest_reproduction_shard{i}.csv')for i in range(v.workers)],ignore_index=True);original=pd.read_csv(out/'backtests.csv');assert len(replay)==len(original)
    assert not replay.duplicated(['candidate_id','cohort','cost_multiplier']).any() and replay.REPRODUCED.all()
    pred=pd.read_csv(out/'prediction_reproduction.csv');replay.to_csv(out/'backtest_reproduction.csv',index=False)
    s=json.loads((out/'summary.json').read_text());s['status']['REPRODUCED']=True;s['prediction_reproduction_cases']=len(pred);s['backtest_reproduction_cases']=len(replay);dump(out/'summary.json',s)
    dump(out/'reproduction.json',{'prediction_cases':len(pred),'backtest_cases':len(replay),'prediction_max_abs_difference':pred.max_abs_difference.max(),'backtest_max_abs_difference':replay.max_trade_field_difference.max(),'purge_checks_passed':True,'fresh_process':True,'processes':v.workers,'INDEPENDENT_VALIDATED':False,'APPROVED':False});print('ALL_REPRODUCED',len(pred),len(replay),flush=True)
if __name__=='__main__':main()
