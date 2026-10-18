import numpy as np,pandas as pd
from services.trading.bplus.work14.research import make_signal
from services.trading.bplus.work14.analysis import monday,longest
from services.trading.bplus.work13.axis_all import vintage

def test_negative_ev_never_forced_even_high_probability():
    x=pd.DataFrame({'atr':[10.,10.],'own_vol20':[.01,.02]},index=pd.date_range('2025-01-01',periods=2,freq='15min',tz='UTC'));x.attrs['vol_cut']=.015
    p=np.array([[.1,0,.8,0,0,0,.99,-.1,.5],[.1,0,.8,0,0,0,.99,.5,-.1]])
    assert (make_signal(p,x,240,'meta','ev_cal',0).side==0).all()

def test_fourfold_cost_margin_requires_positive_ev():
    x=pd.DataFrame({'atr':[10.,10.],'own_vol20':[.01,.01]},index=pd.date_range('2025-01-01',periods=2,freq='15min',tz='UTC'));x.attrs['vol_cut']=.015
    p=np.tile([.1,0,.8,0,0,0,.8,.39,.39],(2,1));p[1,7:]=.41
    assert make_signal(p,x,240,'meta','ev_cal',0).side.tolist()==[0,1]

def test_quota_total_is_not_weekly_compliance():
    counts=np.array([8,0,0,0]);assert counts.sum()>=8;assert not (counts>=2).all()

def test_session_week_sunday_evening_maps_monday():
    idx=pd.DatetimeIndex(['2025-01-05T23:30:00Z','2025-01-06T00:15:00Z'])
    assert monday(idx).tolist()==[pd.Timestamp('2025-01-06')]*2

def test_vintage_future_revision_cannot_change_past():
    z=pd.DataFrame({'date':['2024-01-01','2024-02-01','2024-01-01'],'realtime_start':['2024-02-10','2024-03-10','2024-04-10'],'value':[10.,11.,99.]})
    a=vintage(z);b=vintage(z.iloc[:2]);pd.testing.assert_frame_equal(a.iloc[:2].reset_index(drop=True),b.reset_index(drop=True))
    assert a.iloc[-1].level==11. # old-reference revision cannot displace latest

def test_next_et_day_is_after_full_vintage_date_across_dst():
    dates=pd.Series(pd.to_datetime(['2024-03-10','2024-11-03']))+pd.Timedelta(days=1)
    at=dates.dt.tz_localize('America/New_York').dt.tz_convert('UTC')
    assert at.dt.hour.tolist()==[4,5]

def test_vol_threshold_only_increases_required_edge():
    x=pd.DataFrame({'atr':[10.,10.],'own_vol20':[.01,.02]},index=pd.date_range('2025-01-01',periods=2,freq='15min',tz='UTC'));x.attrs['vol_cut']=.015
    p=np.tile([.1,0,.8,0,0,0,.8,.43,.43],(2,1))
    assert make_signal(p,x,240,'meta','ev_vol',0).side.tolist()==[1,0]

def test_revised_exit_has_explicit_horizon_and_target():
    x=pd.DataFrame({'atr':[10.],'own_vol20':[.01]},index=pd.date_range('2025-01-01',periods=1,tz='UTC'));x.attrs['vol_cut']=.015;p=np.array([[1,0,.8,0,0,0,.8,1,1]])
    assert make_signal(p,x,240,'meta','ev_half',0).minutes.iloc[0]==120
    assert make_signal(p,x,240,'meta','ev_target',0).target.iloc[0]==22.5

def test_no_trade_spells_count_zeros():
    assert longest([True,True,False,True,True,True])==3
