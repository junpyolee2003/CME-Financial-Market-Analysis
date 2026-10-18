from pathlib import Path
import json,hashlib
import numpy as np
import pandas as pd
from ..work12.data import load_minute,load_daily,price_frame,load_news,align_news,AXIS_PATHS,sec,ET


def dump(path,obj):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    Path(path).write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=lambda v:v.item() if isinstance(v,np.generic) else str(v))+'\n')


def macro_frame(repo,index,snapshot=True,extra_days=0):
    out=pd.DataFrame(index=index);audit=[]
    for rel in AXIS_PATHS:
        p=Path(repo)/rel
        if not p.exists():continue
        z=pd.read_csv(p);name=p.stem.replace('_first_release','');isfirst='/alfred/' in rel
        if isfirst:
            # A first-release file is not a full vintage panel. NEVER take the last row
            # of a common vintage date as "latest observation": filter to the newest
            # observation available at that vintage first.
            z['obs']=pd.to_datetime(z.date,utc=True);z['at']=pd.to_datetime(z.realtime_start,utc=True)+pd.Timedelta(days=1+extra_days)
            z['v']=pd.to_numeric(z.value,errors='coerce');policy='FIRST_RELEASE_VINTAGE_DATE_PLUS_1D_ASSUMED_NOT_RECEIPT'
        elif 'release_date' in z:
            z['obs']=pd.to_datetime(z.as_of_date,utc=True);z['at']=pd.to_datetime(z.release_date,utc=True)+pd.Timedelta(days=1+extra_days)
            z['v']=(z.Lev_Money_Positions_Long_All-z.Lev_Money_Positions_Short_All)/z.Open_Interest_All
            policy='CFTC_RULE_RELEASE_PLUS_1D_HOLIDAYS_SHUTDOWNS_UNVERIFIED'
        else:
            z['obs']=pd.to_datetime(z.date,utc=True);z['at']=z['obs']+pd.Timedelta(days=4+extra_days)
            z['v']=pd.to_numeric(z.value,errors='coerce');policy='LATEST_SNAPSHOT_OBS_DATE_PLUS_4D_NOT_PIT'
            if not snapshot:continue
        a=z[['at','obs','v']].dropna().sort_values(['at','obs']).drop_duplicates('at',keep='last')
        # Only newly advancing reference periods update the state. Prevent a vintage
        # release of an old reference period displacing the newest known period.
        a=a[a.obs>=a.obs.cummax()].copy()
        a['change']=a.v.diff();a['pct_change']=a.v.pct_change(fill_method=None).clip(-1,1)
        joined=pd.merge_asof(pd.DataFrame({'at':index}),a,on='at',direction='backward',tolerance=pd.Timedelta(days=120))
        pref='macro_'+name
        for k in ['v','change','pct_change']:out[pref+'_'+k]=joined[k].to_numpy()
        out[pref+'_missing']=out[pref+'_v'].isna().astype(float)
        audit.append({'source':rel,'rows':len(z),'source_observation_start':str(z.obs.min()),'source_observation_end':str(z.obs.max()),'available_start_assumed':str(a['at'].min()),'used_decision_rows':int(out[pref+'_v'].notna().sum()),'policy':policy,'full_revision_history':False,'verified_receipt':False,'snapshot':not isfirst and 'release_date' not in z,'realtime_min':str(z.get('realtime_start',pd.Series(dtype=str)).min()),'realtime_max':str(z.get('realtime_start',pd.Series(dtype=str)).max()),'source_missing_values':int(pd.to_numeric(z.get('value',z['v']),errors='coerce').isna().sum())})
    return out,audit


def prepare(data,repo,out):
    out=Path(out);cache=out/'cache';cache.mkdir(parents=True,exist_ok=True)
    if (cache/'frame.pkl').exists():return pd.read_pickle(cache/'minute.pkl'),pd.read_pickle(cache/'daily.pkl'),pd.read_pickle(cache/'frame.pkl')
    root=Path(data);m,mi=load_minute(root/'market/nq_1min_2022_2025.csv');d,di=load_daily(sorted((root/'market').glob('daily*.csv')))
    x=price_frame(m,d);news,cov=load_news(root/'news/history')
    nf=align_news(news,x.index,cov,lag=5)
    # Preserve archive unknown as missing numerical measurements. "zero news" is
    # allowed only with recent observed archive activity, never asserted uptime.
    ncols=[k for k in nf if k.startswith('news_') or k.startswith('coverage_') and k!='coverage_state']
    numeric=nf[ncols].select_dtypes(include=['number','bool']).astype(float)
    numeric.loc[~nf.coverage_any,[c for c in numeric if c.startswith('news_')]]=np.nan
    for c in numeric:
        if c.startswith('news_') and c!='news_age':numeric[c]=np.sign(numeric[c])*np.log1p(numeric[c].abs())
    x=x.join(numeric);x['archive_any']=nf.coverage_any;x['archive_both']=nf.coverage_both;x['document']=nf.document
    # All historical messages contribute to causal 60m summaries. Recent document
    # uses train-only TFIDF in the model; document IDs never become predictors.
    macro,ma=macro_frame(repo,x.index,True);x=x.join(macro)
    core,_=macro_frame(repo,x.index,False);x.attrs['core_macro_columns']=list(core)
    # Fully observed prior ET calendar-day close from the minute source provides
    # an independent price context. Do not invent complete sessions or fill bars.
    day=m.index.tz_convert(ET).tz_localize(None).normalize()
    ds=m.groupby(day).agg(open=('open','first'),high=('high','max'),low=('low','min'),close=('close','last'),n=('close','size'))
    ds['own_ret1']=ds.close.pct_change(fill_method=None);ds['own_ret5']=ds.close.pct_change(5,fill_method=None)
    ds['own_vol20']=ds.close.pct_change(fill_method=None).rolling(20).std();ds['own_trend20']=ds.close/ds.close.rolling(20).mean()-1
    ds['own_observed_minutes']=ds.n;ds['at']=(ds.index+pd.Timedelta(days=1)).tz_localize(ET).tz_convert('UTC')
    own=pd.merge_asof(pd.DataFrame({'at':x.index}),ds[['at']+[k for k in ds if k.startswith('own_')]],on='at',direction='backward',tolerance=pd.Timedelta(days=5))
    for c in own:
        if c!='at':x[c]=own[c].to_numpy()
    # Relative supplier daily features are research inputs; supplier absolute ATR
    # never sizes orders on the differently adjusted minute price scale.
    x['regime_id']=((x.own_trend20.abs()>.02).astype(int)+2*(x.own_vol20>.015).astype(int)).astype(int)
    x.attrs['price_columns']=[c for c in x if c.startswith(('ret','vol','ma_','rsi_','m15_','minute_','own_')) and not c.endswith('warm')]+['atr','range','body','log_volume','hour_sin','hour_cos','rth','weekday']+[c for c in x if c.startswith('d_') and c not in ('d_close','d_atr','d_support_distance','d_resistance_distance')]
    x.attrs['news_columns']=list(numeric);x.attrs['macro_columns']=list(macro)
    # Full inventory including nested prior research (audit filenames only).
    inventory=[]
    import zipfile
    for p in sorted(root.rglob('*')):
        if p.is_file():
            inventory.append({'path':str(p.relative_to(root)),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
            if p.suffix=='.zip':
                with zipfile.ZipFile(p) as z:
                    dump(out/'audit'/('nested_'+p.stem+'.json'),[{'path':i.filename,'bytes':i.file_size} for i in z.infolist()])
    dump(out/'audit/data_inventory.json',inventory);dump(out/'audit/minute.json',mi);dump(out/'audit/daily.json',di);dump(out/'audit/news_archive.json',cov)
    pd.DataFrame(ma).to_csv(out/'audit/macro_availability.csv',index=False)
    missing=x.select_dtypes(include='number').isna().mean().rename('missing_fraction').rename_axis('feature').reset_index();missing.to_csv(out/'audit/feature_missing.csv',index=False)
    gap=m.index.to_series().diff().dt.total_seconds();pd.DataFrame({'next_open':m.index,'gap_seconds':gap.to_numpy(),'unexpected':m.unexpected_gap.to_numpy()}).loc[gap.to_numpy()>60].to_csv(out/'audit/gaps.csv',index=False)
    dump(out/'audit/limitations.json',{'timestamp':'ET start labels assumed, decision at complete5m+1s; execution next not-yet-started minute open','daily_source':'unverified continuous NQ adjustment and calendar-day/session alignment; ratios used; no provider absolute ATR order sizing','MNQ_contracts':'NOT_AVAILABLE','bid_ask':'NOT_AVAILABLE','verified_roll_schedule':'NOT_AVAILABLE; same Work12 wide quarterly block','real_news_receipts_edits_deletions':'NOT_AVAILABLE; archival publication+5m assumption, not as-received replay','macro':'first-release date not verified clock; latest snapshots are separate assumption-based extension NOT PIT; CFTC rule holiday/shutdown caveat','outside_supervised_window':['2026 October Telegram group/photos','FNSPID not downloaded'],'2025':'previously inspected NOT independent holdout','original_uncommitted_work':'not observable in new environment, not presumed complete'})
    for name,v in [('minute',m),('daily',d),('frame',x)]:v.to_pickle(cache/(name+'.pkl'))
    print('DATA_READY',len(m),len(d),len(x),len(news),'archive_both',int(x.archive_both.sum()),flush=True)
    return m,d,x
