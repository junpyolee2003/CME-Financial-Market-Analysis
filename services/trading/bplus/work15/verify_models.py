"""Repeat actual model loading and stored-prediction parity without fitting."""
from pathlib import Path
import argparse,time
import numpy as np,pandas as pd
from ..work13.data import dump
from .inference import FrozenModels

def main(assets,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True);start=time.perf_counter();r=FrozenModels(assets)
    loaded=r.load_all();pd.DataFrame(loaded).to_csv(out/'model_loading.csv',index=False);rows=[]
    for c in r.cases.values():
        p=r.predict(c['id'],r.frame_for(c['id']));expected=np.array(c['expected']);err=float(abs(p-expected).max())
        if err>=1e-10:raise AssertionError((c['id'],err))
        rows.append(dict(case_id=c['id'],work=c['work'],rows=len(p),max_abs_difference=err,passed=True))
    pd.DataFrame(rows).to_csv(out/'prediction_reproduction.csv',index=False)
    dump(out/'model_parity.json',dict(model_files_loaded=len(loaded),work13_files=sum(z['path'].startswith('work13/') for z in loaded),work14_files=sum(z['path'].startswith('work14/') for z in loaded),groups=len(rows),prediction_rows=sum(z['rows'] for z in rows),max_abs_difference=max(z['max_abs_difference'] for z in rows),passed=True,elapsed_seconds=time.perf_counter()-start,tolerance=1e-10,independent=False,new_fit_calls=0,execution_permitted=False,extra27_scope='Work13 all-axis/matched extra models loaded, no extra prediction-context parity claim',alias_scope='15 Work14 selected aliases plus345 non-alias groups; 30 Work14 frozen-controls duplicate model files counted separately'))
    print('PASS_MODEL_LOADING_AND_PARITY',len(loaded),len(rows),flush=True)
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--assets',required=True);a.add_argument('--out',required=True);v=a.parse_args();main(v.assets,v.out)
