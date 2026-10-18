"""Causality/execution tests, not profitability assertions."""
from copy import deepcopy
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from services.trading.bplus.work12.data import load_minute,resample_complete,technical,align_news
from services.trading.bplus.work12.models import Model,TCN,SEED
from services.trading.bplus.work12.backtest import simulate,core,summarize,daily_equity
from services.trading.bplus.work12.pipeline import signals_for,fit_price
from services.trading.bplus.work12.reference import vector_candidates,work10_rule_signals
from services.trading.bplus.technical import library_candidates
from services.trading.core import Bar

def minutes(n=100):
    ix=pd.date_range('2025-01-06T14:00Z',periods=n,freq='min')
    c=100+np.arange(n)*.25
    return pd.DataFrame({'open':c,'high':c+.5,'low':c-.5,'close':c+.25,'volume':100,
      'segment':0,'session':0,'unexpected_gap':False,'roll_window':False},index=ix)

def signal(m,i=5,stop=3,target=6,days=0,hold=10):
    t=m.index[i]
    return pd.DataFrame({'side':[1],'stop':[stop],'target':[target],'minutes':[hold],'days':[days],
      'available_at':[t+pd.Timedelta(seconds=1)]},index=[t])

def test_complete_resample_never_interpolates_missing_minute():
    m=minutes(30);a=resample_complete(m,5);assert len(a)==6
    b=resample_complete(m.drop(m.index[2]),5)
    assert m.index[0]+pd.Timedelta(minutes=5)not in b.index
    assert a.iloc[0].volume==500

def test_features_prefix_invariant_and_actual_clock():
    m=minutes(400);a=technical(resample_complete(m.iloc[:300],5));b=technical(resample_complete(m,5))
    pd.testing.assert_frame_equal(a,b.loc[a.index])
    t15=technical(resample_complete(m,15),frequency=15)
    assert t15.hour_sin.iloc[0]==pytest.approx(np.sin((9+.25)*2*np.pi/24))

def test_bad_ticks_and_duplicate_times_are_quarantined(tmp_path):
    m=minutes(5);z=m[['open','high','low','close','volume']].copy();z['timestamp ET']=m.index.tz_convert('America/New_York').strftime('%m/%d/%Y %H:%M')
    z.iloc[1,z.columns.get_loc('close')]+=.1;z=pd.concat([z,z.iloc[[2]]])
    p=tmp_path/'m.csv';z.to_csv(p,index=False);d,info=load_minute(p)
    assert len(d)==3 and info['duplicate_times_removed']==2 and info['invalid_ohlcv_or_tick']==1

def news_frame(t):
    return pd.DataFrame({'published':[t],'channel':['financialjuice'],'text':['CPI falls actual 2.0 forecast 2.2'],
      **{k:[1.]for k in ('fed','inflation','jobs','tech','risk','tone','novelty','importance','source_fj')}})

def test_news_future_publication_and_future_day_activity_never_leak():
    t=pd.Timestamp('2025-03-06T10:00Z');n=news_frame(t)
    cov=[{'channel':'financialjuice','daily_counts':{'2025-03-06':1}},{'channel':'WalterBloomberg','daily_counts':{}}]
    # Include another channel later on the same day. It must NOT set an earlier coverage feature.
    later=news_frame(t+pd.Timedelta(hours=5));later['channel']='WalterBloomberg'
    ix=pd.date_range(t-pd.Timedelta(minutes=10),periods=7,freq='5min')
    a=align_news(pd.concat([n,later]).sort_values('published'),ix,cov,lag=5)
    assert a.loc[t].news_count==0 and not a.loc[t].coverage_fj
    assert a.loc[t+pd.Timedelta(minutes=5)].news_count==1
    assert not a.coverage_wb.any()

def test_next_available_open_and_stop_first():
    m=minutes(50);m.loc[m.index[6],['high','low']]=[120,80]
    tr,eq,e=simulate(m,signal(m))
    assert tr.iloc[0].entry_time==m.index[6] and tr.iloc[0].reason=='STOP'
    assert e['ambiguous_stop_target_minutes']==1 and tr.iloc[0].net_usd<0

def test_unknown_future_gap_does_not_filter_entry_and_is_censored():
    m=minutes(30);m.loc[m.index[10],'unexpected_gap']=True
    tr,_,_=simulate(m,signal(m,stop=50,target=100,hold=25))
    assert len(tr)==1 and tr.iloc[0].entry_time==m.index[6]
    assert tr.iloc[0].reason=='CENSORED_DATA_GAP' and tr.iloc[0].censor_penalty_points>0

def test_one_contract_risk_rejection_and_duplicate_signal():
    m=minutes(50);tr,_,e=simulate(m,signal(m,stop=600,target=1200))
    assert len(tr)==0 and e['risk_blocked_entries']==1
    s=signal(m)
    with pytest.raises(ValueError,match='DUPLICATE'):simulate(m,pd.concat([s,s]))

def test_true_multisession_exit_not_fifteen_minutes():
    n=10;t=np.arange(n,dtype=np.int64)*86400+1736000000
    o=np.repeat(100.,n);hi=o+1;lo=o-1;sid=np.repeat(np.arange(5),2).astype(np.int64)
    side=np.zeros(n,dtype=np.int64);side[0]=1
    stops=np.repeat(20.,n);targets=np.repeat(40.,n);mins=np.zeros(n,dtype=np.int64);days=np.zeros(n,dtype=np.int64);days[0]=5
    tr,_,_,_,_,_,_=core(t,o,hi,lo,o,sid,np.zeros(n,dtype=np.bool_),np.zeros(n,dtype=np.bool_),np.ones(n,dtype=np.bool_),side,stops,targets,mins,days)
    assert len(tr)==1 and tr[0,1]>=8 and tr[0,12]>4*86400

def test_fitted_tcn_changes_convolution_and_is_deterministic():
    rng=np.random.default_rng(4);x=rng.normal(size=(256,48));y=(x[:,-4:].mean(axis=1)>0).astype(int)
    a=TCN(epochs=1).fit(x,y);b=TCN(epochs=1).fit(x,y)
    np.testing.assert_allclose(a.predict_proba(x),b.predict_proba(x),atol=0,rtol=0)
    initial=np.random.default_rng(SEED).normal(0,.12,(3,4,8))
    assert not np.array_equal(a.w,initial)

def test_horizon_purge_excludes_unmatured_labels(tmp_path):
    ix=pd.date_range('2023-01-01',periods=600,freq='5min',tz='UTC');rng=np.random.default_rng(4)
    x=pd.DataFrame({'d_ret1':rng.normal(size=600),'y5':rng.normal(size=600),'end5':ix+pd.Timedelta(days=5)},index=ix)
    cutoff=ix[-1]+pd.Timedelta(days=4)
    _,_,meta=fit_price('ridge',x,'B',5,cutoff,x.iloc[-2:])
    assert pd.Timestamp(meta['fit_label_end'])<cutoff and meta['fit_rows']<len(x)

def test_news_cannot_originate_or_reverse_price_setup():
    ix=pd.date_range('2025-01-06T14:00Z',periods=3,freq='5min')
    x=pd.DataFrame({'atr':2.,'d_atr':20.,'available_at':ix+pd.Timedelta(seconds=1)},index=ix)
    s=signals_for(x,np.array([.5,.6,.6]),np.array([.9,.2,.9]),'A30',.53)
    assert list(s.index)==[ix[-1]] and s.iloc[0].side==1 and not s.iloc[0].execution_permitted

def test_work10_reference_candidates_match_frozen_library():
    b=resample_complete(minutes(450),5);vector=vector_candidates(b)
    bars=[Bar(at.to_pydatetime(),r.open,r.high,r.low,r.close,r.volume)for at,r in b.iterrows()]
    for end in (35,45,70,90):
        original=library_candidates(bars[:end]);adapted=vector[end-1]
        assert [(c['family'],c['side'])for c in original]==[(c['family'],c['side'])for c in adapted]
        for a,z in zip(original,adapted):
            for key in ('level','atr','stop_points','target_points'):assert a[key]==pytest.approx(z[key],abs=1e-9)
    assert vector_candidates(b.iloc[:3])==[[],[],[]]
    assert len(work10_rule_signals(b))>0

def test_no_news_inference_uses_P_threshold_as_well_as_P_probability(tmp_path):
    import joblib,json
    from services.trading.bplus.work12.inference import predict
    root=tmp_path/'models'/'fold';root.mkdir(parents=True);sel=tmp_path/'selection'/'fold';sel.mkdir(parents=True)
    m=Model('ridge',['atr']).fit(pd.DataFrame({'atr':np.arange(10)}),np.ones(10));m.constant=.54
    joblib.dump(m,root/'ridge_A30.joblib')
    (sel/'ridge.json').write_text(json.dumps({'A30_P':{'threshold':.53},'A30_F':{'threshold':.56}}))
    data={'contract':'NQ_CONTINUOUS_PROXY','completed_bar_close':'2025-01-01T10:00Z','available_at':'2025-01-01T10:00:01Z',
        'daily_available_at':'2025-01-01T05:00Z','price_features':{'atr':2.},'daily_features':{}}
    p=predict(root,'ridge','A',30,data,'P');f=predict(root,'ridge','A',30,data,'F')
    assert p['decision']==f['decision']=='LONG'and f['threshold']==.53 and not f['news_used']
    (root/'ridge_A30.json').write_text(json.dumps({'cutoff_exclusive':'2026-01-01T00:00:00Z'}))
    with pytest.raises(ValueError,match='TRAINED_AFTER'):predict(root,'ridge','A',30,data)

def test_multiday_equity_CVaR_and_sliced_replay_cache():
    m=minutes(3000);tr,eq,e=simulate(m,signal(m));result=summarize(tr,eq,e)
    assert np.isfinite(result['cvar95_daily_usd'])and daily_equity(eq).attrs=={}
    sliced=m.iloc[1400:];tr2,eq2,e2=simulate(sliced,signal(sliced));assert np.isfinite(summarize(tr2,eq2,e2)['cvar95_daily_usd'])
