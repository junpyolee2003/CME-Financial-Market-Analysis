"""Causal, receipt-aware SHADOW inputs. Golden REPLAY is a separate route."""
import re
import numpy as np,pandas as pd
from ..work12.data import price_frame,resample_complete,technical,ET

SERIES=('CPIAUCSL','CPILFESL','GDPC1','ICSA','INDPRO','PAYEMS','PCEPI','PCEPILFE','PPIFIS','RSAFS','UNRATE')
# Historical daily OHLCV features were part of the frozen Work13 training
# schema. The live source supplies no verified long-run daily candles yet:
# expose missing values, never synthetic daily returns or technicals.
DAILY_FEATURES=tuple(
    ['d_ret'+str(n) for n in (1,3,5,10,20,60,120)]
    + [f'd_{kind}{n}' for n in (5,20,60) for kind in ('vol','trend')]
    + ['d_atr','d_range','d_volume','d_support_distance',
       'd_resistance_distance','d_close']
)

def utc(value):
    t=pd.Timestamp(value)
    if t.tzinfo is None:raise ValueError('TIMEZONE_REQUIRED')
    return t.tz_convert('UTC')
def validate_observation(row,now):
    r=dict(row);kind=r.get('kind');received=utc(r['received_at']);now=utc(now)
    if received>now:raise ValueError('FUTURE_RECEIPT')
    if kind=='bar':
        if not re.fullmatch(r'MNQ[HMUZ]\d{2}',r.get('contract','')):raise ValueError('EXACT_MNQ_QUARTER_REQUIRED')
        start=utc(r['start_at']);end=start+pd.Timedelta(minutes=1)
        if end>received or end>now or not r.get('completed'):raise ValueError('INCOMPLETE_OR_FUTURE_BAR')
        if start.second or start.microsecond:raise ValueError('MINUTE_START_REQUIRED')
        vals=np.array([r[k] for k in ['open','high','low','close','volume']],float)
        if not np.isfinite(vals).all() or (vals[:4]<=0).any() or vals[4]<0:raise ValueError('INVALID_OHLCV')
        o,h,l,c,v=vals
        if h<max(o,c,l) or l>min(o,c,h) or not np.allclose(vals[:4]*4,np.round(vals[:4]*4),atol=1e-9,rtol=0):raise ValueError('INVALID_OHLC_OR_TICK')
        if r.get('source')!='LS_DEMO' or not r.get('actual_contract'):raise ValueError('ACTUAL_LS_DEMO_MNQ_REQUIRED')
        if not r.get('provider_clock_verified') or not r.get('roll_verified'):raise ValueError('CLOCK_OR_ROLL_NOT_VERIFIED')
        return 'bar:'+r['contract']+':'+start.isoformat(),r
    if kind=='macro':
        if r.get('series') not in SERIES or r.get('source')!='ALFRED_VINTAGE' or not r.get('vintage_verified'):raise ValueError('UNVERIFIED_MACRO_SOURCE')
        if not np.isfinite(float(r['value'])):raise ValueError('INVALID_MACRO_VALUE')
        vintage=pd.Timestamp(r['vintage_date']).normalize()
        if vintage.tzinfo is not None:raise ValueError('VINTAGE_DATE_ONLY_REQUIRED')
        floor=(vintage+pd.Timedelta(days=1)).tz_localize(ET).tz_convert('UTC')
        if utc(r['available_at'])<max(floor,received):raise ValueError('MACRO_AVAILABILITY_BACKDATED')
        if pd.Timestamp(r['observation_date'])>vintage:raise ValueError('MACRO_OBSERVATION_AFTER_VINTAGE')
        return 'macro:'+r['series']+':'+r['observation_date']+':'+r['vintage_date']+':'+str(r.get('revision',0)),r
    if kind=='news':
        published=utc(r['published_at']);available=utc(r['available_at'])
        if published>received or available<received or available<published:raise ValueError('NEWS_RECEIPT_OR_EDIT_BACKDATED')
        if r.get('edited_at') and (utc(r['edited_at'])>received or available<utc(r['edited_at'])):raise ValueError('NEWS_REVISION_BACKDATED')
        if not r.get('channel') or not r.get('message_id'):raise ValueError('NEWS_PROVENANCE_REQUIRED')
        return 'news:'+r['channel']+':'+str(r['message_id'])+':'+str(r.get('revision',0)),r
    raise ValueError('UNSUPPORTED_OBSERVATION_KIND')

def minute_features(z):
    z=z.copy();z['segment']=(z.index.to_series().diff().dt.total_seconds()!=60).cumsum().to_numpy()
    dummy=pd.DataFrame({'d_trend20':[np.nan],'d_vol20':[np.nan],'source_date':['UNUSED_SUPPLIER_DAILY']},index=pd.DatetimeIndex([z.index[0]-pd.Timedelta(days=1)]))
    x=price_frame(z,dummy);day=z.index.tz_convert(ET).tz_localize(None).normalize();ds=z.groupby(day).agg(close=('close','last'),n=('close','size'))
    ds['own_ret1']=ds.close.pct_change(fill_method=None);ds['own_ret5']=ds.close.pct_change(5,fill_method=None);ds['own_vol20']=ds.close.pct_change(fill_method=None).rolling(20).std();ds['own_trend20']=ds.close/ds.close.rolling(20).mean()-1;ds['own_observed_minutes']=ds.n;ds['at']=(ds.index+pd.Timedelta(days=1)).tz_localize(ET).tz_convert('UTC')
    own=pd.merge_asof(pd.DataFrame({'at':x.index}),ds[['at']+[k for k in ds if k.startswith('own_')]],on='at',direction='backward',tolerance=pd.Timedelta(days=5))
    for col in own:
        if col!='at':x[col]=own[col].to_numpy()
    return x

def sparse_minute_features(z):
    """Compute only observed 5m/1m features when no complete 15m bar exists.

    The frozen Work14 P models have trained imputers. Leave unavailable m15,
    20-day/daily and rolling features missing; never fill with fabricated bars,
    historical golden data or apparent zeros. A real completed 5m bar is the
    minimum necessary observation for the existing 5m-trained architecture.
    """
    completed5=resample_complete(z,5)
    if completed5.empty:
        return pd.DataFrame()
    x=completed5.join(technical(completed5))
    x['minute_return']=z.close.pct_change(fill_method=None).reindex(
        x.index-pd.Timedelta(minutes=1)).to_numpy()
    x['minute_range']=((z.high-z.low)/z.close).reindex(
        x.index-pd.Timedelta(minutes=1)).to_numpy()
    segments=(x.index.to_series().diff()!=pd.Timedelta(minutes=5)).cumsum()
    for lag in range(12):
        for name in ('ret1','range','body','log_volume'):
            x[f'seq_{lag}_{name}']=x[name].groupby(segments).shift(lag)
    unavailable_15m=[
        *(f'{prefix}{period}' for prefix in ('ret','vol') for period in (1,3,6,12,24)),
        'atr','range','body','ma_distance','rsi_signed','vol_ratio',
        'log_volume','warm','hour_sin','hour_cos','rth','weekday',
    ]
    for name in unavailable_15m:
        x['m15_'+name]=np.nan
    x['d_trend20']=np.nan
    x['d_vol20']=np.nan
    # The ordinary full-history path publishes the five own_* fields.
    # Keep exactly the same schema with unavailable real-history statistics
    # explicitly missing, allowing the frozen model's fitted imputer to run.
    for name in ('own_ret1','own_ret5','own_vol20','own_trend20'):
        x[name]=np.nan
    # This coverage metric is computable from genuine received bars.
    x['own_observed_minutes']=np.nan
    for name in DAILY_FEATURES:
        x[name]=np.nan
    x['source_date']=None
    x['daily_available_at']=pd.NaT
    x['regime']='UNKNOWN'
    x['available_at']=x.index+pd.Timedelta(seconds=1)
    return x


def macro_last_known_values(observations,series,decision_at):
    """Carry forward the latest *received and available* macro vintage.

    Monthly/quarterly releases remain usable until their next verified release.
    There is deliberately NO age-based expiry. Never backdate a receipt:
    a record first received Sunday cannot be used in a Friday replay.
    """
    decision_at=utc(decision_at)
    records=[r for r in observations
             if r['kind']=='macro' and r['series']==series
             and utc(r['received_at'])<=decision_at
             and utc(r['available_at'])<=decision_at]
    if not records:return None
    state={};prev=np.nan;val=np.nan;change=np.nan;pct=np.nan
    groups={}
    for r in records:groups.setdefault(utc(r['available_at']),[]).append(r)
    for _,items in sorted(groups.items()):
        for r in sorted(items,key=lambda r:r['observation_date']):
            state[r['observation_date']]=float(r['value'])
        val=state[max(state)]
        change=val-prev
        pct=np.clip(val/prev-1,-1,1) if np.isfinite(prev) and prev else np.nan
        prev=val
    return val,change,pct


def shadow_frame(observations,now,case,expected_contract='MNQZ26',*,reference_only=False):
    now=utc(now);bars=[r for r in observations if r['kind']=='bar' and utc(r['received_at'])<=now and utc(r['start_at'])+pd.Timedelta(minutes=1)<=now]
    if not bars:return None,['NO_ACTUAL_COMPLETED_MNQ_BARS']
    contract=expected_contract;bars=[r for r in bars if r['contract']==contract]
    if not bars:return None,['CONFIGURED_ACTUAL_MNQ_CONTRACT_MISSING']
    bars=sorted(bars,key=lambda r:utc(r['start_at']))
    last=utc(bars[-1]['start_at'])+pd.Timedelta(minutes=1)
    if not reference_only and (now-last).total_seconds()>120:return None,['STALE_MNQ_DATA']
    c=case;v=c.get('effective_variant','')
    if (c['work'] not in ('work13','work14') or
        (c['work']=='work14' and v in ['original','restricted_first','restricted_vintage'])):
        return None,['UNVERIFIED_SUPPLIER_DAILY_OR_SNAPSHOT_INPUTS_REPLAY_ONLY']
    z=pd.DataFrame([{k:r[k] for k in ['open','high','low','close','volume']} for r in bars],index=pd.DatetimeIndex([utc(r['start_at']) for r in bars]))
    # Never synthesize gaps. Preserve the Work12 feature definitions when a
    # genuine completed 15m candle exists; otherwise use observed 5m candles
    # and represent unavailable long-window features as missing.
    z['segment']=(z.index.to_series().diff().dt.total_seconds()!=60).cumsum().to_numpy()
    completed5=resample_complete(z,5)
    if completed5.empty:
        return None,['NO_COMPLETE_ACTUAL_5M_BAR']
    completed15=resample_complete(z,15)
    x=minute_features(z) if not completed15.empty else sparse_minute_features(z)
    if x.empty:
        return None,['NO_COMPLETE_ACTUAL_5M_BAR']
    # The final 5m observation may be up to five minutes behind a fresh 1m
    # receipt. The current 1m feed has already passed a 120-second freshness
    # check above. Do not require 35 contiguous 15m bars or 21 daily closes.
    x=x.iloc[[-1]].copy()
    for name in DAILY_FEATURES:
        if name not in x.columns:
            x[name]=np.nan
    if not reference_only and not 0<=(now-x.index[0]).total_seconds()<=300:
        return None,['NO_FRESH_COMPLETED_5M_BAR']
    # A real observed price/volume bar is required even if the frozen model
    # can impute missing rolling/daily features.
    if (not np.isfinite(x[['open','high','low','close','volume']].iloc[0].to_numpy(float)).all()
        or x['close'].iloc[0]<=0):
        return None,['ACTUAL_5M_PRICE_OR_VOLUME_MISSING']
    observed_dates=int(z.index.tz_convert(ET).normalize().nunique())
    x.attrs['input_coverage']={
        'actual_1m_bars':len(z),
        'completed_5m_bars':len(completed5),
        'completed_15m_bars':len(completed15),
        'observed_et_dates':observed_dates,
        'missing_long_window_features_allowed':True,
        'data_from_actual_ls_demo':True,
    }
    # The Work14 P model has a fitted numerical imputer. Missing daily or
    # 15m features remain missing, not replaced with invented observations.
    x['archive_any']=False
    x['document']=''
    news=[r for r in observations if r['kind']=='news' and utc(r['available_at'])<=x.index[0] and utc(r['available_at'])>x.index[0]-pd.Timedelta(days=1)]
    # Use original Work12 text-derived fields, never Gold's separate scoring scale.
    # No live news => news-aware groups fail closed rather than fabricate zeros.
    from .news_live_features import make_news_features
    live_news=make_news_features(news,x.index[0])
    if c.get('group') in ('PN','PMN','PMN_core','R','H') and not live_news['coverage_any']:
        return None,['LIVE_NEWS_COVERAGE_MISSING']
    for name,value in live_news.items():
        if name in ('news_receipt_causal','gold_scoring_used_as_model_features','coverage_state'):
            continue
        x[name]=value
    # Unknown daily trend/volatility does not imply a flat/low-vol regime.
    # Keep regime_id missing rather than inventing regime 0 for short history.
    daily_ready=x['own_trend20'].notna() & x['own_vol20'].notna()
    regime=((x['own_trend20'].abs()>.02).astype(int)+2*(x['own_vol20']>.015).astype(int))
    x['regime_id']=regime.where(daily_ready,np.nan)
    # Every macro-bearing family, including full PMN, requires PIT-verified
    # ALFRED inputs. Never mislabel price+news-only as a three-source model.
    # Never fill missing macro inputs with historical golden or revised values.
    if c['group'] in ('PM','PMN','PMN_core','R','H'):
        for series in SERIES:
            macro_values=macro_last_known_values(observations,series,now if reference_only else x.index[0])
            if macro_values is None:return None,['PIT_MACRO_MISSING:'+series]
            val,change,pct=macro_values
            # Slow-release indicators retain their latest verified as-of vintage.
            # Observation age is not a price-feed freshness threshold. Never
            # allow receipts whose available_at exceeds the decision time.
            for k,value in [('v',val),('change',change),('pct_change',pct),('missing',0.)]:x['safe_vintage_'+series+'_'+k]=value
    x.attrs['contract']=contract;x.attrs['last_completed_bar_at']=last.isoformat();x.attrs['reference_only']=reference_only;return x,[]
