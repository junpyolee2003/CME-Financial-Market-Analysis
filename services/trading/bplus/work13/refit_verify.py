"""Limited fresh-training determinism check, distinct from all artifact replays."""
from pathlib import Path
import json,warnings
import numpy as np,pandas as pd,joblib
from .models import Bundle

def run(out):
    warnings.filterwarnings('ignore');out=Path(out);x=pd.read_pickle(out/'cache/frame.pkl');f=x[(x.index.minute%15==0)&(x.warm==True)&(x.index>=pd.Timestamp('2023-01-01',tz='UTC'))];rows=[]
    cases=[('linear_P_2024H1_h30',out/'models/2024H1/linear_P_30_outer.joblib',out/'folds/2024H1/linear_P_h30_repro.npz',30,False),('lightgbm_P_2023H2_h60',out/'models/2023H2/lightgbm_P_60_outer.joblib',out/'folds/2023H2/lightgbm_P_h60_repro.npz',60,False),('lightgbm_ALL_AXIS_2023H2_h60',out/'all_axis_folds/2023H2/outer.joblib',out/'all_axis_folds/2023H2/predictions.npz',60,True)]
    for name,path,predpath,h,axis in cases:
        frame=pd.read_pickle(out/'cache/axis_all_frame.pkl') if axis else f;meta=json.loads(path.with_suffix('.json').read_text());l=pd.read_pickle(out/'cache'/f'labels_{h}.pkl')
        good=(frame.index>=pd.Timestamp(meta['fit_start']))&(frame.index<=pd.Timestamp(meta['fit_feature_end']))&l.long_R.notna()&l.short_R.notna()&(l.end_sec<=meta['fit_label_end_sec']);tr=frame[good]
        saved=joblib.load(path);assert len(tr)==saved.rows
        fresh=Bundle(saved.algorithm,saved.columns,saved.text).fit(tr,l.loc[tr.index]);ref=np.load(predpath);ix=pd.to_datetime(ref['times'][:64],unit='s',utc=True);p=fresh.predict(frame.reindex(ix));expected=ref['pred'][:64,:6];diff=float(np.max(np.abs(p-expected)));assert diff<1e-10,(name,diff)
        calls=sum(len(v) if isinstance(v,list) else int(not isinstance(v,float)) for v in fresh.heads.values());rows.append({'case':name,'fit_rows':len(tr),'predictions':len(ix),'max_abs_difference':diff,'estimator_fit_calls':calls,'scope':'THREE_SELECTED_BUNDLES_ONLY_NOT_ALL_TRAINING_FITS','REPRODUCED':True,'INDEPENDENT_VALIDATED':False})
        print('FRESH_TRAIN_REPRODUCED',name,diff,flush=True)
    pd.DataFrame(rows).to_csv(out/'fresh_training_reproduction.csv',index=False)
if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser();a.add_argument('--out',required=True);v=a.parse_args();run(v.out)
