"""Causal/economic invariants for structural Work13 changes."""
import numpy as np,pandas as pd,pytest
from services.trading.bplus.work13.labels import make
from services.trading.bplus.work13.models import Bundle,Meta
from services.trading.bplus.work13.pipeline import score_signals,stats
from services.trading.bplus.work13.data import macro_frame
from services.trading.bplus.work12.backtest import simulate

def minute(n=100):
    ix=pd.date_range('2025-01-06T14:00Z',periods=n,freq='min');o=np.repeat(100.,n)
    return pd.DataFrame({'open':o,'high':o+.5,'low':o-.5,'close':o,'volume':100,'segment':0,'session':0,'unexpected_gap':False,'roll_window':False},index=ix)

def test_labels_equal_execution_stop_first_and_cost():
    m=minute();f=pd.DataFrame({'atr':[2.]},index=[m.index[5]])
    m.loc[m.index[6],['high','low']]=[110.,90.]
    l=make(m,f,30);p=np.array([[0,0,.6,0,.7,.3,.6]])
    sig=score_signals(p,'direction',0,f,30);tr,eq,ex=simulate(m,sig,cost=2)
    assert tr.iloc[0].entry_time==m.index[6]
    assert l.iloc[0].long_R==pytest.approx(tr.net_points.iloc[0]/3.)
    assert l.iloc[0].long_R==pytest.approx(-5/3)

def test_labels_include_unknown_gap_without_deleting_entry():
    m=minute();f=pd.DataFrame({'atr':[10.]},index=[m.index[5]]);m.loc[m.index[10],'unexpected_gap']=True
    l=make(m,f,30);sig=score_signals(np.array([[0,0,.6,0,.7,.3,.6]]),'direction',0,f,30)
    tr,_,_=simulate(m,sig)
    assert tr.reason.iloc[0]=='CENSORED_DATA_GAP'
    assert l.long_R.iloc[0]==pytest.approx(tr.net_points.iloc[0]/15.)
    assert l.end_sec.iloc[0]>=m.index[5].timestamp()+31*60

def test_short_label_matches_execution():
    m=minute();f=pd.DataFrame({'atr':[2.]},index=[m.index[5]])
    m.loc[m.index[8],['low','close']]=[93.,94.]
    l=make(m,f,30);p=np.array([[0,1,.4,0,.2,.8,.6]])
    tr,_,_=simulate(m,score_signals(p,'net',0,f,30))
    assert tr.side.iloc[0]==-1 and l.short_R.iloc[0]==pytest.approx(tr.net_points.iloc[0]/3.)

def test_hold_explicit_and_first_session_pnl_in_returns():
    m=minute();f=pd.DataFrame({'atr':[2.]},index=[m.index[5]])
    p=np.array([[-.1,-.2,.6,.8,.1,.1,.4]])
    for task in ['net','triple','meta']:
        tr,eq,ex=simulate(m,score_signals(p,task,0,f,30));met,dd=stats(tr,eq,ex,m)
        assert len(tr)==0 and dd.sum()==0 and met['net_usd']==0
    tr,eq,ex=simulate(m,score_signals(p,'direction',0,f,30));met,dd=stats(tr,eq,ex,m)
    assert dd.sum()==pytest.approx(-4.) and met['equity_pnl_identity_error']==0

def test_tfidf_fit_on_training_only_and_unknown_news_missing():
    x=pd.DataFrame({'a':np.arange(30),'news':np.nan,'document':['initial market report']*30})
    l=pd.DataFrame({'long_R':np.linspace(-1,1,30),'short_R':np.linspace(1,-1,30),'direction':np.arange(30)%2})
    b=Bundle('linear',['a','news'],text=True).fit(x,l)
    probe=x.iloc[:2].copy();probe['document']='unseenfuturetoken';before=dict(b.tfidf.vocabulary_)
    b.predict(probe);assert b.tfidf.vocabulary_==before and 'unseenfuturetoken' not in before

def test_macro_never_uses_observation_before_assumed_availability(tmp_path):
    p=tmp_path/'data/raw/alfred';p.mkdir(parents=True)
    pd.DataFrame({'date':['2024-01-01','2024-02-01'],'value':[1,999],'realtime_start':['2024-02-10','2024-03-10']}).to_csv(p/'CPIAUCSL_first_release.csv',index=False)
    ix=pd.date_range('2024-02-09',periods=5,freq='D',tz='UTC');a,_=macro_frame(tmp_path,ix,False)
    assert a.iloc[:2].macro_CPIAUCSL_v.isna().all() and a.iloc[2].macro_CPIAUCSL_v==1
    assert not (a.macro_CPIAUCSL_v==999).any()

def test_snapshot_only_features_are_distinguished_from_first_release(tmp_path):
    p=tmp_path/'data/raw/nq';p.mkdir(parents=True)
    pd.DataFrame({'date':['2024-01-01'],'value':[20],'realtime_start':['2026-10-01']}).to_csv(p/'VXNCLS.csv',index=False)
    ix=pd.date_range('2024-01-04',periods=3,tz='UTC');extension,a=macro_frame(tmp_path,ix,True);core,_=macro_frame(tmp_path,ix,False)
    assert extension.macro_VXNCLS_v.iloc[1]==20 and len(core.columns)==0
    assert a[0]['policy'].endswith('NOT_PIT') and a[0]['snapshot']

def test_empty_archive_does_not_train_a_synthetic_text_signal():
    x=pd.DataFrame({'a':np.linspace(-1,1,40),'news':np.nan,'document':['']*40})
    l=pd.DataFrame({'long_R':x.a,'short_R':-x.a,'direction':(x.a>0).astype(int)})
    price=Bundle('linear',['a']).fit(x,l);news=Bundle('linear',['a','news'],text=True).fit(x,l)
    assert not news.text_active
    np.testing.assert_allclose(price.predict(x),news.predict(x),atol=1e-6)

def test_old_reference_period_never_replaces_a_newer_public_period(tmp_path):
    p=tmp_path/'data/raw/alfred';p.mkdir(parents=True)
    pd.DataFrame({'date':['2024-01-01','2024-02-01','2023-12-01'],'value':[1,2,999],'realtime_start':['2024-02-10','2024-03-10','2024-04-10']}).to_csv(p/'CPIAUCSL_first_release.csv',index=False)
    ix=pd.date_range('2024-04-10',periods=3,tz='UTC');a,_=macro_frame(tmp_path,ix,False)
    assert (a.macro_CPIAUCSL_v==2).all()

def test_all_release_revision_panel_never_uses_a_future_revision():
    from services.trading.bplus.work13.axis_all import vintage
    z=pd.DataFrame({'date':['2024-01-01','2024-02-01','2024-01-01'],'value':[1.,2.,999.],'realtime_start':['2024-02-10','2024-03-10','2024-04-10']})
    a=vintage(z);assert a.level.tolist()==[1.,2.,2.]
    assert a['at'].iloc[0]==pd.Timestamp('2024-02-11',tz='UTC')
    assert a.revision_count.tolist()==[0,0,1]
    pd.testing.assert_frame_equal(vintage(z.iloc[:2]),a.iloc[:2].reset_index(drop=True))
