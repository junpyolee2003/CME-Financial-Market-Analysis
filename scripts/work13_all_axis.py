"""Bounded two-worker all-source ablation with the same five main WFO folds."""
import argparse,sys,subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from services.trading.bplus.work13.axis_all import prepare,replay
from services.trading.bplus.work13.pipeline import FOLDS

def main():
    a=argparse.ArgumentParser();a.add_argument('--axis',required=True);a.add_argument('--out',required=True);a.add_argument('--workers',type=int,default=2);v=a.parse_args();out=Path(v.out)
    for n in ['all_axis_folds','all_axis_trades','all_axis_daily','all_axis_signals']:(out/n).mkdir(exist_ok=True)
    if not (out/'cache/axis_all_frame.pkl').exists():prepare(v.axis,v.out)
    def run(fold):
        tag=fold[0]
        with (out/f'all_axis_train_{tag}.log').open('w') as log:subprocess.run([sys.executable,'-m','services.trading.bplus.work13.axis_all','--axis',v.axis,'--out',v.out,'--fold',tag],stdout=log,stderr=subprocess.STDOUT,check=True)
        print('ALL_AXIS_FOLD_DONE',tag,flush=True)
    with ThreadPoolExecutor(max_workers=v.workers) as ex:list(ex.map(run,FOLDS))
    replay(v.axis,v.out)
if __name__=='__main__':main()
