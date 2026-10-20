"""Exploratory cost-stressed NQ -> MNQ proxy, not an execution backtest.

Fit before 2025; choose one probability threshold on 2025H1; report
2025H2 unchanged. All years are previously exposed; no strategy approval.
"""
import argparse,json
from pathlib import Path
import numpy as np,pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from scripts.work15_price_only_candidate import ROOT,FEATURES,make_dataset
from scripts.work15_work12_source_preflight import audit
from services.trading.bplus.work12.data import load_minute

def score(d,prob,threshold,cost):
    side=np.where(prob>=threshold,1,np.where(prob<=1-threshold,-1,0))
    valid=np.isfinite(d.next_open.to_numpy())&np.isfinite(d.next_close.to_numpy())
    side=np.where(valid,side,0)
    gross=side*(d.next_close.to_numpy()-d.next_open.to_numpy())*2.
    net=gross-(side!=0)*2.*cost*2. # 2 points base round-trip; $2/point MNQ proxy
    traded=net[side!=0]
    return {'trades':int((side!=0).sum()),'net_usd':float(net.sum()),
            'gross_usd':float(gross.sum()),
            'win_rate':float((traded>0).mean()) if len(traded) else None,
            'mean_trade_net_usd':float(traded.mean()) if len(traded) else None}

def run(out):
    manifest=audit(ROOT)
    if manifest['status']!='SOURCE_READY':raise ValueError('WORK12_DATA_NOT_READY')
    market=next(r['path'] for r in manifest['files'] if r['file']=='market/nq_1min_2022_2025.csv')
    m,_=load_minute(market);d=make_dataset(m)
    train=d[d.index<'2025-01-01']
    valid=d[(d.index>='2025-01-01')&(d.index<'2025-07-01')]
    test=d[d.index>='2025-07-01']
    if min(map(len,(train,valid,test)))<500:raise ValueError('INSUFFICIENT_SPLITS')
    model=HistGradientBoostingClassifier(max_iter=120,max_leaf_nodes=15,learning_rate=.05,l2_regularization=5.,random_state=131018)
    model.fit(train[FEATURES],train.label)
    pv=model.predict_proba(valid[FEATURES])[:,1]
    pt=model.predict_proba(test[FEATURES])[:,1]
    thresholds=[.50,.525,.55,.575,.60,.625,.65]
    # Selection cost is most conservative modeled 4x; HOLD allowed.
    choices=[(float(score(valid,pv,t,4)['net_usd']),t) for t in thresholds]
    best=max(choices,key=lambda z:(z[0],z[1]))
    threshold=best[1] if best[0]>0 else None
    report={'status':'EXPLORATORY_PRICE_COST_CHECK','mode':'RESEARCH_ONLY',
        'selection':'2025H1_ONLY_4X_COST_POSITIVE_ELSE_HOLD',
        'threshold':threshold,'validation_choices':[{'threshold':t,'net_4x_usd':n} for n,t in choices],
        'validation':{},'exposed_2025H2':{},'execution_permitted':False,'approved':False,
        'historical_test_independent':False,'fills_verified':False,
        'model_artifact_saved':False,
        'limitations':['NEXT_15M_OPEN_ENTRY_AND_CLOSE_EXIT_OPTIMISTIC_SIMULATION',
         'NQ_CONTINUOUS_MNQ_2USD_PER_POINT_PROXY',
         'UNVERIFIED_ROLL_AND_BROKER_FILLS','2025_ALREADY_EXPOSED_NO_INDEPENDENT_TEST']}
    for cm in (1,2,4):
        report['validation'][str(cm)]=score(valid,pv,threshold,cm) if threshold is not None else score(valid,np.full(len(valid),.5),.65,cm)
        report['exposed_2025H2'][str(cm)]=score(test,pt,threshold,cm) if threshold is not None else score(test,np.full(len(test),.5),.65,cm)
    path=Path(out).resolve()
    if ROOT==path or ROOT in path.parents:raise ValueError('OUTPUT_MUST_BE_OUTSIDE_REPOSITORY')
    path.mkdir(parents=True,exist_ok=True)
    target=path/'price_cost_report.json'
    if target.exists():raise FileExistsError('REPORT_EXISTS')
    target.write_text(json.dumps(report,indent=2))
    return report
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True)
    args=p.parse_args();print(json.dumps(run(args.out),indent=2))
