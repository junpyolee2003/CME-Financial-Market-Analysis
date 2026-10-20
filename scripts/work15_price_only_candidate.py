"""Price-only chronological NQ research baseline; no Work15 trading interface.

Previously used historical data: the test split is an exposed retrospective
comparison, NEVER an independent forward acceptance result.
"""
from __future__ import annotations
import argparse,json,hashlib
from pathlib import Path
import numpy as np,pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score,accuracy_score,log_loss
from services.trading.bplus.work12.data import load_minute,resample_complete
from scripts.work15_work12_source_preflight import audit

ROOT=Path(__file__).resolve().parents[1]
FEATURES=['ret1','ret3','range1','range3','vol3','vol12','hour_sin','hour_cos']
def make_dataset(m):
    bars=resample_complete(m,15)
    seg=(bars.index.to_series().diff()!=pd.Timedelta(minutes=15)).cumsum()
    close=bars.close
    f=pd.DataFrame(index=bars.index)
    f['ret1']=close.groupby(seg).pct_change(fill_method=None)
    f['ret3']=close.groupby(seg).pct_change(3,fill_method=None)
    f['range1']=(bars.high-bars.low)/close
    f['range3']=f['range1'].groupby(seg).transform(lambda x:x.rolling(3).mean())
    f['vol3']=f['ret1'].groupby(seg).transform(lambda x:x.rolling(3).std())
    f['vol12']=f['ret1'].groupby(seg).transform(lambda x:x.rolling(12).std())
    et=bars.index.tz_convert('America/New_York')
    f['hour_sin']=np.sin(2*np.pi*(et.hour+et.minute/60)/24)
    f['hour_cos']=np.cos(2*np.pi*(et.hour+et.minute/60)/24)
    # Forecast following 15-minute close; reject label crossing any break.
    future=close.groupby(seg).shift(-1)
    # At the decision bar close, next bar open/close are future outcomes only.
    # Never use these columns as model features.
    f['next_open']=bars.open.groupby(seg).shift(-1)
    f['next_close']=future
    r=future/close-1
    f['label']=(r>0).astype(int)
    f['future_return']=r
    f=f.replace([np.inf,-np.inf],np.nan).dropna(subset=FEATURES+['future_return'])
    return f

def research(out):
    pre=audit(ROOT)
    if pre['status']!='SOURCE_READY':raise ValueError('HASH_VERIFIED_WORK12_MARKET_DATA_REQUIRED')
    market=next(r['path'] for r in pre['files'] if r['file']=='market/nq_1min_2022_2025.csv')
    m,info=load_minute(market)
    f=make_dataset(m)
    tr=f[f.index<pd.Timestamp('2025-01-01',tz='UTC')]
    va=f[(f.index>=pd.Timestamp('2025-01-01',tz='UTC'))&(f.index<pd.Timestamp('2025-07-01',tz='UTC'))]
    te=f[f.index>=pd.Timestamp('2025-07-01',tz='UTC')]
    if min(len(tr),len(va),len(te))<500:raise ValueError('INSUFFICIENT_CHRONOLOGICAL_SPLITS')
    model=HistGradientBoostingClassifier(max_iter=120,max_leaf_nodes=15,learning_rate=.05,l2_regularization=5.,random_state=131018)
    model.fit(tr[FEATURES],tr.label)
    def evaluate(d):
        p=model.predict_proba(d[FEATURES])[:,1]
        return {'rows':len(d),'auc':float(roc_auc_score(d.label,p)),
                'accuracy':float(accuracy_score(d.label,p>=.5)),
                'log_loss':float(log_loss(d.label,p))}
    result={'status':'RESEARCH_PRICE_BASELINE_TRAINED','model':'HistGradientBoostingClassifier',
      'features':FEATURES,'horizon_minutes':15,'train':evaluate(tr),'validation':evaluate(va),'exposed_2025_test':evaluate(te),
      'historical_test_independent':False,'trading_strategy_evaluated':False,'execution_permitted':False,
      'candidate_only':True,'model_artifact_saved':False,'source':'SHA256_VERIFIED_WORK12_NQ_CONTINUOUS',
      'limitations':['KNOWN_2025_HOLDOUT_PREVIOUSLY_EXPOSED','ROLL_ADJUSTMENTS_UNVERIFIED',
                     'NO_SPREAD_SLIPPAGE_COMMISSION_BACKTEST','NOT_A_WORK13_OR_WORK14_REPLACEMENT']}
    out=Path(out).resolve()
    if ROOT in out.parents or out==ROOT:raise ValueError('OUTPUT_MUST_BE_OUTSIDE_REPOSITORY')
    out.mkdir(parents=True,exist_ok=True)
    target=out/'price_baseline_report.json'
    if target.exists():raise FileExistsError('REPORT_EXISTS_USE_NEW_DIRECTORY')
    target.write_text(json.dumps(result,indent=2))
    return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True)
    a=p.parse_args()
    print(json.dumps(research(a.out),indent=2))
