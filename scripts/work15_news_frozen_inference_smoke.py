"""Offline frozen inference smoke check with receipt-causal live-news features.

Uses immutable golden model fixture to supply historical PRICE/MACRO values,
but overwrites its NEWS fields using a controlled historical-time observation.
A successful result DOES NOT prove live price/macro feed integration or execution.
"""
import argparse,json
import numpy as np
from services.trading.bplus.work15.inference import FrozenModels
from services.trading.bplus.work15.news_live_features import make_news_features

def main(assets):
    models=FrozenModels(assets)
    selected=[]
    for group in ('P','PN','PM','PMN','PMN_core','R','H'):
        eligible=[(cid,c) for cid,c in models.cases.items() if c.get('work')=='work13' and c.get('group')==group]
        if eligible:selected.append(sorted(eligible,key=lambda q:q[0])[-1][0])
    outcome=[]
    for cid in selected:
        try:
            frame=models.frame_for(cid,1).copy()
            at=frame.index[-1]
            received=at-pd.Timedelta(minutes=5)
            row={'kind':'news','channel':'FinancialJuice','message_id':'999999',
                'text':'Fed rate cut Nasdaq higher',
                'published_at':(received-pd.Timedelta(seconds=5)).isoformat(),
                'received_at':received.isoformat(),'available_at':received.isoformat(),'revision':0}
            features=make_news_features([row],at)
            for name,value in features.items():
                if name in frame and name!='document':frame[name]=value
                elif name=='document':frame[name]=value
            prediction=models.predict(cid,frame)
            finite=bool(np.isfinite(prediction).all())
            outcome.append({'case_id':cid,'status':'FINITE_PREDICTION' if finite else 'NONFINITE_PREDICTION',
                            'prediction_shape':list(prediction.shape),'news_count':features['news_count']})
        except Exception as exc:
            outcome.append({'case_id':cid,'status':'FAILED','error_type':type(exc).__name__,
                            'error':str(exc)[:130]})
    return {'status':'OFFLINE_GOLDEN_REPLAY_NEWS_SMOKE',
            'passed':sum(x['status']=='FINITE_PREDICTION' for x in outcome),
            'tested':len(outcome),'results':outcome,
            'live_data_verified':False,'execution_permitted':False,
            'golden_historical_price_macro_used':True}
if __name__=='__main__':
    import pandas as pd
    p=argparse.ArgumentParser();p.add_argument('--assets',required=True)
    a=p.parse_args();print(json.dumps(main(a.assets),indent=2))
