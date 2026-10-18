"""Immutable source ingestion, causal features and explicitly assumed availability."""
from pathlib import Path
import hashlib,json,re
import numpy as np
import pandas as pd

ET='America/New_York'
AH=(15,30,60)
BH=(1,3,5,10,20)
AXIS_PATHS=tuple('data/raw/alfred/'+n+'_first_release.csv'for n in ('CPIAUCSL','CPILFESL','GDPC1','ICSA','INDPRO','PAYEMS','PCEPI','PCEPILFE','PPIFIS','RSAFS','UNRATE'))+tuple('data/raw/fred/'+n+'.csv'for n in ('DGS10','DGS2','VIXCLS','DTWEXBGS','T10YIE','BAMLH0A0HYM2','DFF'))+('data/raw/nq/WALCL.csv','data/raw/nq/VXNCLS.csv','data/raw/cftc/tff/NQ_209742.csv')
WORDS={
 'fed':r'\b(fed|fomc|powell|federal reserve|rate hike|rate cut)\b',
 'inflation':r'\b(cpi|ppi|inflation|consumer prices)\b',
 'jobs':r'\b(payroll|unemployment|nonfarm|jobless|nfp)\b',
 'tech':r'\b(nvidia|nvda|nasdaq|apple|aapl|microsoft|msft|amd|semiconductor)\b',
 'risk':r'\b(war|tariff|sanction|missile|wti|oil|natural gas|geopolitical|attack)\b',
 'up':r'\b(rise|rises|surge|higher|beat|beats|bullish|rally|soar)\b',
 'down':r'\b(fall|falls|drop|drops|lower|miss|misses|bearish|slump|plunge)\b'}

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def sec(index):return pd.DatetimeIndex(index).as_unit('ns').asi8//10**9
def asutc(t):return pd.Timestamp(t,tz='UTC') if pd.Timestamp(t).tzinfo is None else pd.Timestamp(t).tz_convert('UTC')

def load_minute(path):
    d=pd.read_csv(path,usecols=['timestamp ET','open','high','low','close','volume'])
    local=pd.to_datetime(d.pop('timestamp ET'),format='%m/%d/%Y %H:%M',errors='coerce')
    ix=pd.DatetimeIndex(local).tz_localize(ET,ambiguous='NaT',nonexistent='NaT').tz_convert('UTC')
    d.index=ix;raw=len(d);badtime=int(ix.isna().sum());d=d[~d.index.isna()].sort_index()
    duplicate=int(d.index.duplicated(keep=False).sum());d=d[~d.index.duplicated(keep=False)]
    valid=np.isfinite(d).all(axis=1)&(d[['open','high','low','close']]>0).all(axis=1)&(d.volume>=0)
    valid&=(d.high>=d[['open','close']].max(axis=1))&(d.low<=d[['open','close']].min(axis=1))
    valid&=np.isclose(d[['open','high','low','close']].to_numpy()*4,np.round(d[['open','high','low','close']].to_numpy()*4)).all(axis=1)
    invalid=int((~valid).sum());d=d[valid].copy()
    delta=d.index.to_series().diff().dt.total_seconds().fillna(60)
    d['segment']=(delta!=60).cumsum().astype('int32')
    et=d.index.tz_convert(ET);day=et.tz_localize(None).normalize()+pd.to_timedelta((et.hour>=18).astype(int),unit='D')
    d['session']=pd.factorize(day,sort=True)[0].astype('int32')
    # Known scheduled close windows versus unobserved in-session holes. No fill is invented.
    prev=et.to_series().shift(1)
    scheduled=(delta>=3600)&((prev.dt.hour>=16)&(et.hour>=18))
    d['unexpected_gap']=((delta>60)&~scheduled).to_numpy()
    # Conservative, predeclared quarterly window; actual contract IDs/roll adjustments unavailable.
    rollmap={}
    for x in pd.unique(day):
        x=pd.Timestamp(x)
        third=pd.Timestamp(x.year,x.month,1)+pd.offsets.WeekOfMonth(week=2,weekday=4)
        rollmap[x]=x.month in (3,6,9,12) and third-pd.Timedelta(days=10)<=x<=third+pd.Timedelta(days=1)
    d['roll_window']=pd.Series(day,index=d.index).map(rollmap).to_numpy(dtype=bool)
    info={'rows_raw':raw,'rows_valid':len(d),'invalid_time':badtime,'duplicate_times_removed':duplicate,'invalid_ohlcv_or_tick':invalid,
          'start':str(d.index.min()),'end':str(d.index.max()),'years':d.groupby(d.index.year).size().to_dict(),
          'minute_segments':int(d.segment.max()+1),'unexpected_gap_starts':int(d.unexpected_gap.sum()),
          'timestamp_policy':'ET START label research assumption; completed at timestamp+1m; decision+1s implies next-minute open, not elapsed open',
          'contract_policy':'continuous NQ, unverified adjustments/roll IDs; MNQ $2/point proxy only'}
    return d,info

def resample_complete(d,minutes):
    b=d.resample(f'{minutes}min',label='right',closed='left').agg(open=('open','first'),high=('high','max'),low=('low','min'),
       close=('close','last'),volume=('volume','sum'),n=('open','count'),seg0=('segment','first'),seg1=('segment','last'))
    return b[(b.n==minutes)&(b.seg0==b.seg1)].drop(columns=['n','seg0','seg1'])

def technical(b,prefix='',frequency=5):
    parts=[];segment=(b.index.to_series().diff().dt.total_seconds()!=frequency*60).cumsum()
    # Every rolling input is past/current only. Windows reset at data/session gaps.
    for _,g in b.groupby(segment):
        c=g.close;v=pd.DataFrame(index=g.index)
        tr=pd.concat([g.high-g.low,(g.high-c.shift()).abs(),(g.low-c.shift()).abs()],axis=1).max(axis=1)
        for k in (1,3,6,12,24):
            v['ret'+str(k)]=c.pct_change(k,fill_method=None)
            v['vol'+str(k)]=c.pct_change(fill_method=None).rolling(max(k,3)).std()
        v['atr']=tr.rolling(14).mean();v['range']=(g.high-g.low)/c;v['body']=(c-g.open)/c
        v['ma_distance']=(c/c.rolling(20).mean()-1);v['rsi_signed']=(c.diff().rolling(14).mean()/c.diff().abs().rolling(14).mean())
        v['vol_ratio']=g.volume/g.volume.rolling(20).mean().replace(0,np.nan)
        v['log_volume']=np.log1p(g.volume);v['warm']=np.arange(len(g))>=34
        parts.append(v)
    x=pd.concat(parts).reindex(b.index)
    et=b.index.tz_convert(ET);x['hour_sin']=np.sin((et.hour+et.minute/60)*2*np.pi/24)
    x['hour_cos']=np.cos((et.hour+et.minute/60)*2*np.pi/24)
    x['rth']=((et.hour>=9)&(et.hour<16)).astype(int);x['weekday']=et.weekday
    return x.add_prefix(prefix)

def load_daily(paths):
    allrows=[]
    for path in paths:
        z=pd.read_csv(path);out=pd.DataFrame({'date':pd.to_datetime(z['날짜'])})
        for src,dst in [('시가','open'),('고가','high'),('저가','low'),('종가','close')]:out[dst]=pd.to_numeric(z[src].astype(str).str.replace(',',''),errors='coerce')
        def vol(x):
            t=str(x).replace(',','');m=1000 if t.endswith('K') else 1e6 if t.endswith('M') else 1
            try:return float(t.rstrip('KM'))*m
            except ValueError:return np.nan
        out['volume']=z['거래량'].map(vol);allrows.append(out)
    d=pd.concat(allrows).sort_values('date');conflicts=int((d.groupby('date').close.nunique()>1).sum())
    dup=int(d.date.duplicated().sum());d=d.drop_duplicates('date').set_index('date')
    ok=(d.high>=d[['open','close']].max(axis=1))&(d.low<=d[['open','close']].min(axis=1))&(d[['open','close','high','low']]>0).all(axis=1)
    invalid=int((~ok).sum());d=d[ok]
    c=d.close;tr=pd.concat([d.high-d.low,(d.high-c.shift()).abs(),(d.low-c.shift()).abs()],axis=1).max(axis=1)
    f=pd.DataFrame(index=d.index)
    for k in (1,3,5,10,20,60,120):f['d_ret'+str(k)]=c.pct_change(k,fill_method=None)
    for k in (5,20,60):
        f['d_vol'+str(k)]=c.pct_change(fill_method=None).rolling(k).std();f['d_trend'+str(k)]=c/c.rolling(k).mean()-1
    f['d_atr']=tr.rolling(14).mean();f['d_range']=(d.high-d.low)/c;f['d_volume']=np.log1p(d.volume)
    f['d_support_distance']=(c-d.low.rolling(20).min())/f.d_atr
    f['d_resistance_distance']=(d.high.rolling(20).max()-c)/f.d_atr
    f['d_close']=c
    for lag in range(12):
        for source,name in [('d_ret1','ret1'),('d_range','range'),('d_trend5','body'),('d_volume','log_volume')]:
            f[f'seq_{lag}_{name}']=f[source].shift(lag)
    # Only a completed date is available after NEXT ET midnight. This is a research delay, not measured receipt.
    available=(d.index+pd.Timedelta(days=1)).tz_localize(ET).tz_convert('UTC')
    f.index=available;f['source_date']=d.index.astype(str)
    for h in BH:
        f['y'+str(h)]=(c.shift(-h)/c-1).to_numpy()
        f['end'+str(h)]=pd.Series(available,index=available).shift(-h).to_numpy()
    f['risk_vol5']=c.pct_change(fill_method=None).rolling(5).std().shift(-5).to_numpy()
    f['risk_up5']=(d.high[::-1].rolling(5).max()[::-1].shift(-1)/c-1).to_numpy()
    f['risk_down5']=(1-d.low[::-1].rolling(5).min()[::-1].shift(-1)/c).to_numpy()
    f['risk_vol20']=c.pct_change(fill_method=None).rolling(20).std().shift(-20).to_numpy()
    f['risk_up20']=(d.high[::-1].rolling(20).max()[::-1].shift(-1)/c-1).to_numpy()
    f['risk_down20']=(1-d.low[::-1].rolling(20).min()[::-1].shift(-1)/c).to_numpy()
    return f,{'rows':len(d),'start':str(d.index.min()),'end':str(d.index.max()),'duplicates_removed':dup,'conflicting_dates':conflicts,'invalid_rows':invalid,'availability':'NEXT_ET_MIDNIGHT_ASSUMED_NOT_RECEIPT','daily_forecast_label':'known daily close to future close is forecast target only, never an executable same-close return'}

def price_frame(m,daily):
    b=resample_complete(m,5);x=technical(b)
    b15=resample_complete(m,15);x15=technical(b15,frequency=15).add_prefix('m15_')
    x=pd.merge_asof(x.sort_index(),x15.sort_index(),left_index=True,right_index=True,tolerance=pd.Timedelta(minutes=15),direction='backward')
    x['minute_return']=m.close.pct_change(fill_method=None).reindex(b.index-pd.Timedelta(minutes=1)).to_numpy()
    x['minute_range']=((m.high-m.low)/m.close).reindex(b.index-pd.Timedelta(minutes=1)).to_numpy()
    seg=(b.index.to_series().diff()!=pd.Timedelta(minutes=5)).cumsum()
    for lag in range(12):
        for name in ('ret1','range','body','log_volume'):
            x[f'seq_{lag}_{name}']=x[name].groupby(seg).shift(lag)
    x=pd.concat([b,x],axis=1);x=x.loc[:,~x.columns.duplicated()]
    daily_inputs=[c for c in daily if c.startswith('d_')]+['source_date']
    d=daily[daily_inputs].copy();d['daily_available_at']=d.index
    x=pd.merge_asof(x.sort_index(),d.sort_index(),left_index=True,right_index=True,direction='backward',tolerance=pd.Timedelta(days=8))
    for h in AH:
        entry=m.open.reindex(b.index+pd.Timedelta(minutes=1)).to_numpy();last=m.close.reindex(b.index+pd.Timedelta(minutes=h)).to_numpy()
        a=m.segment.reindex(b.index+pd.Timedelta(minutes=1)).to_numpy();z=m.segment.reindex(b.index+pd.Timedelta(minutes=h)).to_numpy()
        x['y'+str(h)]=np.where(a==z,last/entry-1,np.nan)
        x['end'+str(h)]=b.index+pd.Timedelta(minutes=h+1)
    x['regime']=np.where(x.d_trend20.abs()>.02,'TREND','RANGE')+'_'+np.where(x.d_vol20>.015,'HIGHVOL','LOWVOL')
    x['available_at']=x.index+pd.Timedelta(seconds=1)
    return x.replace([np.inf,-np.inf],np.nan)

def load_news(directory):
    frames=[];coverage=[]
    for p in sorted(Path(directory).glob('*.jsonl')):
        z=pd.read_json(p,lines=True);z['published']=pd.to_datetime(z.date_utc,utc=True,errors='coerce');z=z.dropna(subset=['published','text'])
        counts=z.groupby(z.published.dt.floor('D')).size()
        coverage.append({'channel':str(z.channel.iloc[0]),'rows':len(z),'first':str(z.published.min()),'last':str(z.published.max()),
         'active_days':len(counts),'years':z.groupby(z.published.dt.year).size().to_dict(),'daily_counts':{str(k.date()):int(v)for k,v in counts.items()},'verified_collector_uptime':False})
        frames.append(z[['channel','id','published','text']])
    n=pd.concat(frames).sort_values(['published','channel','id']);n=n.drop_duplicates(['channel','id'])
    norm=n.text.str.lower().str.replace(r'https?://\S+|@\w+|\|fj','',regex=True).str.replace(r'\s+',' ',regex=True).str.strip()
    n['hash']=norm.map(lambda t:hashlib.sha256(t.encode()).hexdigest())
    # Causal novelty: earlier same normalized story within7d only; later updates are retained.
    previous={};novel=[]
    for t,h in zip(n.published,n['hash']):
        last=previous.get(h);novel.append(1. if last is None or t-last>pd.Timedelta(days=7) else .1);previous[h]=t
    n['novelty']=novel
    for name,pat in WORDS.items():n[name]=n.text.str.contains(pat,case=False,regex=True).astype('float32')
    n['importance']=1+2*n[['fed','inflation','jobs']].max(axis=1)+n[['tech','risk']].max(axis=1)
    n['tone']=n.up-n.down;n['source_fj']=(n.channel.str.lower()=='financialjuice').astype(int)
    return n,coverage

def align_news(news,index,coverage,lag=5):
    n=news.copy();n['available']=n.published+pd.Timedelta(minutes=lag)
    # A publication exactly on a bucket boundary is still used no earlier than that actual available timestamp.
    grid=pd.date_range(min(index.min(),n.available.min().floor('5min')),max(index.max(),n.available.max().ceil('5min')),freq='5min',tz='UTC')
    n['bucket']=n.available.dt.ceil('5min')
    cols=['fed','inflation','jobs','tech','risk','tone','novelty','importance','source_fj']
    grouped=n.groupby('bucket');a=grouped[cols].sum().reindex(grid,fill_value=0)
    a['count']=grouped.size().reindex(grid,fill_value=0)
    f=a.rolling(12,min_periods=1).sum().reindex(index).fillna(0).add_prefix('news_')
    f['news_count15']=a['count'].rolling(3,min_periods=1).sum().reindex(index).fillna(0)
    # latest text is a bounded document; TF-IDF vocabulary is learned separately inside each training fit.
    pos=np.searchsorted(sec(n.available),sec(index),side='right')-1;ok=pos>=0;safe=np.maximum(pos,0)
    age=(sec(index)-sec(n.available)[safe])/60
    f['news_age']=np.where(ok,np.clip(age,0,1440),1440)
    texts=n.text.astype(str).to_numpy();f['document']=np.where(ok&(age<=60),np.array([t[:1600]for t in texts])[safe],'')
    # Observed archive activity is not proof of no-news or collector uptime.
    for c in coverage:
        name='coverage_'+('fj' if c['channel'].lower()=='financialjuice' else 'wb')
        channel=n[n.channel.str.lower()==c['channel'].lower()]
        ci=np.searchsorted(sec(channel.available),sec(index),side='right')-1
        prior=sec(channel.available)[np.maximum(ci,0)]
        f[name]=(ci>=0)&((sec(index)-prior)<=86400)
    f['coverage_any']=f[['coverage_fj','coverage_wb']].any(axis=1)
    f['coverage_both']=f[['coverage_fj','coverage_wb']].all(axis=1)
    f['coverage_state']=np.where(f.coverage_any,np.where(f.news_count>0,'ARCHIVE_RECENT_EVENT','ARCHIVE_ACTIVE_DAY_NO_RECENT_EVENT'),'COLLECTION_UNKNOWN')
    return f

def axis_frame(repo,index):
    root=Path(repo);out=pd.DataFrame(index=index);sources=[]
    for name in sorted(AXIS_PATHS):
        path=root/name
        if not path.is_file():continue
        z=pd.read_csv(path);name=path.stem
        if 'realtime_start'in z:
            available=pd.to_datetime(z.realtime_start,utc=True)+pd.Timedelta(days=1);value=pd.to_numeric(z.value,errors='coerce');policy='FIRST_RELEASE_VINTAGE_PLUS_ONE_UTC_DAY_ASSUMED'
        elif 'release_date'in z:
            available=pd.to_datetime(z.release_date,utc=True)+pd.Timedelta(days=1);value=(z.Lev_Money_Positions_Long_All-z.Lev_Money_Positions_Short_All)/z.Open_Interest_All;policy='CFTC_STORED_RULE_RELEASE_PLUS_ONE_DAY_NOT_VERIFIED_SCHEDULE'
        elif {'date','value'}.issubset(z):
            available=pd.to_datetime(z.date,utc=True)+pd.Timedelta(days=4);value=pd.to_numeric(z.value,errors='coerce');policy='LATEST_SNAPSHOT_PLUS_FOUR_DAY_RESEARCH_LAG_NOT_PIT'
        else:continue
        a=pd.DataFrame({'at':available,'axis_'+name:value}).dropna().sort_values('at').drop_duplicates('at',keep='last')
        joined=pd.merge_asof(pd.DataFrame({'at':index}),a,on='at',direction='backward',tolerance=pd.Timedelta(days=120))
        out['axis_'+name]=joined['axis_'+name].to_numpy();sources.append({'source':str(path.relative_to(root)),'policy':policy,'cells':int(joined['axis_'+name].notna().sum())})
    return out,sources

def manifest(inputs,repo,minute_info,daily_info,coverage,axis_sources):
    files=[]
    for p in sorted(Path(inputs).rglob('*')):
        if p.is_file()and'/previous/'not in str(p):files.append({'path':str(p.relative_to(inputs)),'bytes':p.stat().st_size,'sha256':sha(p)})
    for s in axis_sources:
        p=Path(repo)/s['source'];files.append({'path':s['source'],'bytes':p.stat().st_size,'sha256':sha(p)})
    return {'files':sorted(files,key=lambda r:r['path']),'minute':minute_info,'daily':daily_info,'news':coverage,'axis_sources':sorted(axis_sources,key=lambda r:r['source']),
       'axis_source_selection':list(sorted(AXIS_PATHS)),
       'excluded':[{'data':'2026 October Telegram text/photos','reason':'NO_2022_2025_PRICE_OVERLAP; private group identifiers excluded from features/reports'},
       {'data':'FNSPID/FinBERT','reason':'NOT_AVAILABLE; no downloaded dataset/approved local pretrained weights'},
       {'data':'LS actual live Forward/Gold user SQLite','reason':'PROTECTED_NOT_ACCESSED; no synthetic historical receipt'},
       {'data':'actual bid/ask, dated MNQ contracts and verified roll adjustments','reason':'NOT_AVAILABLE'},
       {'data':'Other current-only fundamental/earnings snapshots and unrelated commodity series','reason':'No aligned historical vintage/target relevance; not silently merged into past MNQ labels'}],
       'exposure':'2022-2025 retrospective expanding WFO; 2025 previously inspected, NOT independent OOS','execution_permitted':False}
