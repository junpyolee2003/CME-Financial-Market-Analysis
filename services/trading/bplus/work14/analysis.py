"""Post-hoc diagnostics only; never feeds research.py model/threshold selection."""
from pathlib import Path
import argparse,json,hashlib,os
import numpy as np,pandas as pd
from scipy.stats import beta
from ..work12.data import asutc,ET
from ..work12.backtest import simulate,block_interval
from ..work13.data import dump
from ..work13.pipeline import stats,FOLDS
from .research import CANDIDATES,VARIANTS

def session_date(idx):
    et=pd.DatetimeIndex(idx).tz_convert(ET)
    return et.tz_localize(None).normalize()+pd.to_timedelta((et.hour>=18).astype(int),unit='D')

def monday(idx):
    d=session_date(idx)
    return d-pd.to_timedelta(d.weekday,unit='D')

def summary(g):
    p=g.net_usd.to_numpy();w=p[p>0];l=p[p<0]
    return dict(trades=len(g),net_usd=float(p.sum()),mean_trade_usd=float(p.mean()) if len(p) else np.nan,win_rate=float((p>0).mean()) if len(p) else np.nan,mean_win_usd=float(w.mean()) if len(w) else np.nan,mean_loss_usd=float(l.mean()) if len(l) else np.nan,payoff_ratio=float(w.mean()/-l.mean()) if len(w) and len(l) else np.nan,profit_factor=float(w.sum()/-l.sum()) if len(l) else np.nan,gross_usd=float(g.gross_points.sum()*2),gap_penalty_usd=float(g.censor_penalty_points.sum()*2),cost_usd=float(g.cost_points.sum()*2),mean_hold_minutes=float(g.holding_seconds.mean()/60) if len(g) else np.nan)

def longest(mask):
    best=run=0
    for v in mask:
        run=run+1 if v else 0;best=max(best,run)
    return best

def events(repo):
    rows=[]
    for p in sorted((Path(repo)/'data/raw/alfred').glob('*_first_release.csv')):
        name=p.stem.replace('_first_release','');z=pd.read_csv(p)
        for day in sorted(set(z.realtime_start)):
            at=pd.Timestamp(day)+pd.Timedelta(hours=9,minutes=15) if name=='INDPRO' else pd.Timestamp(day)+pd.Timedelta(hours=8,minutes=30)
            rows.append(dict(series=name,at=at.tz_localize(ET).tz_convert('UTC'),clock_evidence='STANDARD_RELEASE_CLOCK_PROXY_ON_VINTAGE_DATE_NOT_VERIFIED_EVENT_RECEIPT'))
    return pd.DataFrame(rows).sort_values('at')

def attribute(out,repo):
    out=Path(out);f=pd.read_pickle(out/'cache/focused.pkl');ev=events(repo);ev.to_csv(out/'audit/release_clock_proxies.csv',index=False)
    etimes=pd.DatetimeIndex(ev['at'].drop_duplicates()).asi8;rows=[];intervals=[];perf=[]
    for cid,_,_,_ in CANDIDATES:
        for variant in VARIANTS:
            key=cid+'__'+variant
            for cm in [1,2,4]:
                tr=pd.read_csv(out/'trades'/f'{key}_c{cm}.csv.gz')
                if not len(tr):continue
                entries=pd.to_datetime(tr.entry_time,utc=True);tr['hour_ET']=entries.dt.tz_convert(ET).dt.hour.to_numpy();tr['direction']=np.where(tr.side==1,'LONG','SHORT')
                dec=entries-pd.Timedelta(minutes=1);frame=f.reindex(pd.DatetimeIndex(dec))
                tr['own_vol20']=frame.own_vol20.to_numpy();tr['trend']=np.where(frame.own_trend20.to_numpy()>0,'UP','DOWN')
                ts=pd.DatetimeIndex(entries).asi8;pos=np.searchsorted(etimes,ts);left=etimes[np.maximum(pos-1,0)];right=etimes[np.minimum(pos,len(etimes)-1)];near=np.where(abs(ts-left)<=abs(ts-right),left,right)
                delta=(ts-near)/60e9;tr['nearest_release_minutes_proxy']=delta
                tr['release_bucket']=np.select([(delta>=-60)&(delta<0),(delta>=0)&(delta<=60),(delta>60)&(delta<=240),(delta>=-240)&(delta<-60)],['PRE_60m_PROXY','POST_60m_PROXY','POST_60_240m_PROXY','PRE_60_240m_PROXY'],default='OTHER')
                tr['entry_week']=monday(entries).astype(str);tr['year']=entries.dt.year
                prev=entries.diff().dt.total_seconds()/3600
                tr['cadence']=pd.cut(prev,[-np.inf,24,72,168,np.inf],labels=['within24h','24_72h','72_168h','over168h']).astype(str)
                tr.to_csv(out/'trades'/f'{key}_c{cm}.csv.gz',index=False)
                for factor in ['direction','hour_ET','regime','trend','reason','release_bucket','year','cadence']:
                    for value,g in tr.groupby(factor,dropna=False):rows.append(dict(candidate_id=cid,variant=variant,cost_multiplier=cm,factor=factor,value=value,**summary(g)))
                s=summary(tr);perf.append(dict(candidate_id=cid,variant=variant,cost_multiplier=cm,**s,max_consecutive_losing_trades=longest(tr.net_usd<0),intertrade_hours_median=float(prev.median()),intertrade_hours_max=float(prev.max()),largest_win_share=float(tr.net_usd.max()/tr.net_usd.sum()) if tr.net_usd.sum()>0 else np.nan,without_best5_net_usd=float(tr.net_usd.sum()-tr.net_usd.nlargest(5).sum())))
    pd.DataFrame(rows).to_csv(out/'trade_attribution.csv',index=False);pd.DataFrame(perf).to_csv(out/'expectancy_and_concentration.csv',index=False)

def weekly(out):
    out=Path(out);m=pd.read_pickle(out/'cache/minute.pkl');mm=m[(m.index>=asutc(FOLDS[0][1]))&(m.index<asutc(FOLDS[-1][2]))]
    # Calendar-complete weeks only. Holidays remain; absent trades remain zero.
    first=monday(mm.index[:1])[0]
    if first<session_date(mm.index[:1])[0]:first+=pd.Timedelta(days=7)
    last=monday(mm.index[-1:])[0]-pd.Timedelta(days=7)
    weeks=pd.date_range(first,last,freq='7D');weekrows=[];windows=[];summaries=[];annual=[];fresh=[]
    coverage=pd.Series(1,index=monday(mm.index)).groupby(level=0).sum()
    rng=np.random.default_rng(141018)
    for cid,_,_,_ in CANDIDATES:
        for variant in VARIANTS:
            key=cid+'__'+variant
            for cm in [1,2,4]:
                tr=pd.read_csv(out/'trades'/f'{key}_c{cm}.csv.gz');dd=pd.read_csv(out/'daily'/f'{key}_c{cm}.csv.gz',index_col=0).iloc[:,0];dd.index=pd.to_datetime(dd.index,utc=True)
                entries=pd.to_datetime(tr.entry_time,utc=True) if len(tr) else pd.DatetimeIndex([],tz='UTC')
                counts=pd.Series(1,index=monday(entries)).groupby(level=0).sum().reindex(weeks,fill_value=0)
                pnls=pd.Series(dd.to_numpy(),index=monday(dd.index)).groupby(level=0).sum().reindex(weeks,fill_value=0.)
                for w in weeks:weekrows.append(dict(candidate_id=cid,variant=variant,cost_multiplier=cm,week_start=str(w.date()),trades=int(counts[w]),goal_met=bool(counts[w]>=2),net_mtm_usd=float(pnls[w]),observed_minutes=int(coverage.get(w,0)),calendar_complete=True))
                for i in range(len(weeks)-3):
                    w=weeks[i];ct=counts.iloc[i:i+4].to_numpy();p=pnls.iloc[i:i+4].to_numpy();daily=dd[(monday(dd.index)>=w)&(monday(dd.index)<=weeks[i+3])].to_numpy();eq=np.r_[100000,100000+np.cumsum(daily)];mdd=float(np.max(np.maximum.accumulate(eq)-eq))
                    windows.append(dict(candidate_id=cid,variant=variant,cost_multiplier=cm,start_week=str(w.date()),week1_trades=int(ct[0]),week2_trades=int(ct[1]),week3_trades=int(ct[2]),week4_trades=int(ct[3]),trades=int(ct.sum()),total8_met=bool(ct.sum()>=8),all_weeks2_met=bool(np.all(ct>=2)),net_mtm_usd=float(p.sum()),max_daily_close_drawdown_usd=mdd,zero_trade_weeks=int((ct==0).sum()),overlapping=True,account='CONTINUOUS_NO_RESET'))
                wk=counts.to_numpy();success=wk>=2
                # Circular block-bootstrap of weekly indicator, four-week blocks.
                means=[]
                for _ in range(600):
                    starts=rng.integers(0,len(wk),size=int(np.ceil(len(wk)/4)));ix=np.concatenate([(s+np.arange(4))%len(wk) for s in starts])[:len(wk)];means.append(float(success[ix].mean()))
                ww=[r for r in windows if r['candidate_id']==cid and r['variant']==variant and r['cost_multiplier']==cm]
                # Nonoverlapping four-week groups, all 4 possible origins kept separate.
                for offset in range(4):
                    for j in range(offset,len(weeks)-3,4):
                        q={**ww[j],'offset':offset,'overlapping':False};fresh.append(q)
                summaries.append(dict(candidate_id=cid,variant=variant,cost_multiplier=cm,weeks=len(wk),mean_trades_week=float(wk.mean()),median_trades_week=float(np.median(wk)),weeks_2plus_fraction=float(success.mean()),weekly_block_CI_low=float(np.quantile(means,.025)),weekly_block_CI_high=float(np.quantile(means,.975)),zero_week_fraction=float((wk==0).mean()),longest_zero_trade_weeks=longest(wk==0),fourweek_total8_fraction=float(np.mean([r['total8_met'] for r in ww])),fourweek_each2_fraction=float(np.mean([r['all_weeks2_met'] for r in ww])),fourweek_positive_fraction=float(np.mean([r['net_mtm_usd']>0 for r in ww])),fourweek_mean_net=float(np.mean([r['net_mtm_usd'] for r in ww])),fourweek_median_net=float(np.median([r['net_mtm_usd'] for r in ww])),fourweek_p05_net=float(np.quantile([r['net_mtm_usd'] for r in ww],.05)),fourweek_worst_net=float(min(r['net_mtm_usd'] for r in ww)),fourweek_worst_daily_drawdown=float(max(r['max_daily_close_drawdown_usd'] for r in ww)),estimate_not_guarantee=True))
                for y,g in dd.groupby(dd.index.year):annual.append(dict(candidate_id=cid,variant=variant,cost_multiplier=cm,year=y,net_mtm_usd=float(g.sum()),data_status='DEVELOPMENT_REUSED'))
    for name,rows in [('weekly',weekrows),('fourweek_rolling',windows),('fourweek_nonoverlap',fresh),('frequency_summary',summaries),('annual',annual)]:pd.DataFrame(rows).to_csv(out/(name+'.csv'),index=False)

def fresh_windows(out):
    out=Path(out);m=pd.read_pickle(out/'cache/minute.pkl');ww=pd.read_csv(out/'fourweek_rolling.csv');rows=[]
    (out/'fresh_window_trades').mkdir(exist_ok=True)
    # New competition begins with fresh capital; preserve frozen fold signals,
    # but restart only portfolio accounting at each historical Monday boundary.
    for cid,_,_,_ in CANDIDATES:
        for variant in ['original','restricted_vintage','selected']:
            key=cid+'__'+variant;sig=pd.read_pickle(out/'signals'/(key+'.pkl.gz'))
            starts=ww[(ww.candidate_id==cid)&(ww.variant==variant)&(ww.cost_multiplier==1)].start_week
            for w in starts:
                start=pd.Timestamp(w).tz_localize(ET).tz_convert('UTC')-pd.Timedelta(hours=6);end=(pd.Timestamp(w)+pd.Timedelta(days=25,hours=18)).tz_localize(ET).tz_convert('UTC')
                mm=m[(m.index>=start)&(m.index<end)];s=sig[(sig.index>=start)&(sig.index<end)]
                for cm in [1,2,4]:
                    tr,eq,ex=simulate(mm,s,cost=2.*cm);ct=pd.Series(1,index=monday(pd.to_datetime(tr.entry_time,utc=True))).groupby(level=0).sum() if len(tr) else pd.Series(dtype=int)
                    tr.to_csv(out/'fresh_window_trades'/f'{key}_{w}_c{cm}.csv.gz',index=False)
                    ws=pd.date_range(pd.Timestamp(w),periods=4,freq='7D');ct=ct.reindex(ws,fill_value=0)
                    times=pd.DatetimeIndex(pd.to_datetime(tr.entry_time,utc=True)) if len(tr) else pd.DatetimeIndex([],tz='UTC')
                    inactive=np.diff(np.r_[start.value,times.asi8,end.value])/3.6e12
                    rows.append(dict(candidate_id=cid,variant=variant,cost_multiplier=cm,start_week=w,trades=len(tr),week1_trades=int(ct.iloc[0]),week2_trades=int(ct.iloc[1]),week3_trades=int(ct.iloc[2]),week4_trades=int(ct.iloc[3]),all_weeks2_met=bool((ct>=2).all()),total8_met=bool(ct.sum()>=8),net_usd=float(tr.net_usd.sum()),max_drawdown_usd=ex['max_drawdown_usd'],adverse_intraminute_drawdown_usd=ex['adverse_intraminute_drawdown_usd'],max_consecutive_losing_trades=longest(tr.net_usd<0),longest_zero_trade_weeks=longest(ct==0),max_between_entry_calendar_hours=float(inactive.max()),account='FRESH_100000_FIXED_WFO_SIGNALS_NO_RETUNING'))
            print('FRESH_WINDOWS',key,len(starts)*3,flush=True)
    pd.DataFrame(rows).to_csv(out/'fourweek_fresh_account.csv',index=False)

def placebo(out,repeats=200):
    out=Path(out);m=pd.read_pickle(out/'cache/minute.pkl');mm=m[(m.index>=asutc(FOLDS[0][1]))&(m.index<asutc(FOLDS[-1][2]))];rows=[];rng=np.random.default_rng(141018)
    (out/'placebo_trades').mkdir(exist_ok=True)
    for cid,_,_,_ in CANDIDATES:
        key=cid+'__original';sig=pd.read_pickle(out/'signals'/(key+'.pkl.gz'));z=pd.read_csv(out/'trades'/f'{key}_c1.csv.gz')
        if not len(z):continue
        actual=float(z.net_usd.sum());entrydec=pd.DatetimeIndex(pd.to_datetime(z.entry_time,utc=True)-pd.Timedelta(minutes=1));s=sig.reindex(entrydec).copy();assert s.side.notna().all()
        for j in range(repeats):
            ss=s.copy();ss['side']=rng.choice([-1,1],len(ss));tr,eq,ex=simulate(mm,ss,cost=2.)
            tr.to_csv(out/'placebo_trades'/f'{cid}_{j:03d}.csv.gz',index=False)
            rows.append(dict(candidate_id=cid,replicate=j,trades=len(tr),net_usd=float(tr.net_usd.sum()),actual_original_net=actual,null='RANDOM_SIDE_AT_ACTUAL_SELECTED_ENTRY_OPPORTUNITIES_REPLAYED_WITH_OVERLAP_AND_RISK',diagnostic_only=True))
        print('PLACEBO',cid,flush=True)
    pd.DataFrame(rows).to_csv(out/'random_side_placebo.csv',index=False)

def mnq_audit(raw,out,repo):
    raw=Path(raw);out=Path(out);rows=[];frames={};expected={'NQZ26':'e953239c77ddb45fb972345b52b57f3cf4e5d280586b991b02957eb2c24d0f24','MNQZ26':'c0721ca93a8331568b62ab3f59de882a667f510b6d93d5f92e7d6b4c0f3531be'}
    for p in raw.glob('sanitized_*.json'):
        a=json.loads(p.read_text());z=pd.DataFrame(a['records']);symbol=a['symbol'];frames[symbol]=z
        v=z[['open','high','low','close','volume']].astype(float);ix=pd.to_datetime(z.provider_local_label,format='%Y%m%d%H%M%S');dif=ix.diff().dt.total_seconds()/60
        ohlc=(v.high>=v[['open','close','low']].max(axis=1))&(v.low<=v[['open','close','high']].min(axis=1))&(v.volume>=0)
        tick=np.isclose(v[['open','high','low','close']].to_numpy()*4,np.round(v[['open','high','low','close']].to_numpy()*4)).all(axis=1)
        h=hashlib.sha256(p.read_bytes()).hexdigest();assert h==expected[symbol]
        rows.append(dict(symbol=symbol,rows=len(z),unique_labels=z.provider_local_label.nunique(),invalid_ohlcv=int((~ohlc).sum()),invalid_tick=int((~tick).sum()),non_one_minute_steps=int((dif.dropna()!=1).sum()),naive_missing_minutes=float(np.maximum(dif.dropna()-1,0).sum()),label_start=z.provider_local_label.min(),label_end=z.provider_local_label.max(),raw_sha256=h,hash_matches_prior=True,provider_clock_verified=a['official_clock_verified'],roll_chain_verified=a['continuous_series_verified'],first_live_receipt=False))
    n=frames['NQZ26'];q=frames['MNQZ26'];pair=n.merge(q,on='provider_local_label',suffixes=('_NQ','_MNQ'))
    pair['close_spread_points']=pair.close_NQ.astype(float)-pair.close_MNQ.astype(float)
    # Derived comparison only; raw source archive remains separately protected.
    pair[['provider_local_label','close_spread_points']].to_csv(out/'audit/MNQ_NQ_same_label_spread.csv',index=False)
    pd.DataFrame(rows).to_csv(out/'audit/actual_contract_quality.csv',index=False)
    from services.trading.ls_auth_probe import read_demo_credentials
    key,secret=read_demo_credentials(Path(repo)/'.env')
    receipt=dict(status='BLOCKED_MISSING_DEMO_CREDENTIALS' if not(key and secret) else 'CREDENTIALS_PRESENT_NOT_PROBED',new_authenticated_requests=0,orders=0,account_requests=0,raw_archive_recovered=True,paired_labels=len(pair),spread_min=float(pair.close_spread_points.min()),spread_max=float(pair.close_spread_points.max()),spread_mean=float(pair.close_spread_points.mean()),spread_median=float(pair.close_spread_points.median()),spread_abs_p95=float(pair.close_spread_points.abs().quantile(.95)),raw_bid_ask_rows=0,actual_fills_rows=0,contracts=['NQZ26','MNQZ26'],multiple_expiries=False,rollover_verified=False,clock_policy='CHICAGO_END_RESEARCH_CONVENTION_ACCEPTED_IN_WORK7_NOT_PROVIDER_ATTESTED',independent_profit_validation=False,reason='Only 360 MNQ minutes, previously used in Work3/7, no multimonth roll or historical bid/ask; cannot validate 2023-25 proxy executions',api_capabilities={'o3101':'master','o3105':'current contract quote','o3106':'bid ask','o3103/o3123':'minute charts','o3116/o3136':'ticks','OVC':'trade stream'},execution_permitted=False)
    dump(out/'audit/MNQ_LS_status.json',receipt)

def main():
    a=argparse.ArgumentParser();a.add_argument('action',choices=['all','fresh','placebo','mnq']);a.add_argument('--out',default='work14');a.add_argument('--repo',default='repo');a.add_argument('--raw',default='ls_raw');v=a.parse_args()
    if v.action=='all':attribute(v.out,v.repo);weekly(v.out)
    elif v.action=='fresh':fresh_windows(v.out)
    elif v.action=='placebo':placebo(v.out)
    else:mnq_audit(v.raw,v.out,v.repo)
if __name__=='__main__':main()
