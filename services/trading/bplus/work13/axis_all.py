"""All recoverable GitHub raw sources, vintage-aware revision panel and ablation.

Everything without true vintages is explicitly an assumption-based snapshot
extension. No lag makes a revised/full-sample-estimated series PIT certified.
"""
from pathlib import Path
import re,json,hashlib,warnings,os
import numpy as np,pandas as pd
from ..work12.data import asutc,sec
from ..work12.backtest import simulate
from .data import dump
from .models import Meta,meta_features,save
from .pipeline import fit_unit,choose,score_signals,stats,TASKS,FOLDS


def vintage(z):
    z=z.copy();z['obs']=pd.to_datetime(z.date,utc=True,errors='coerce');z['at']=pd.to_datetime(z.realtime_start,utc=True,errors='coerce')+pd.Timedelta(days=1);z['value']=pd.to_numeric(z.value,errors='coerce');z=z.dropna(subset=['obs','at','value']).sort_values(['at','obs'])
    state={};latest=None;previous=np.nan;rows=[]
    for at,g in z.groupby('at',sort=True):
        changes=[]
        for obs,val in zip(g.obs,g.value):
            if obs in state and state[obs]!=val:changes.append((val-state[obs])/max(abs(state[obs]),1e-6))
            state[obs]=val
            if latest is None or obs>latest:latest=obs
        val=state[latest];dates=sorted(state);prior=state[dates[-2]] if len(dates)>1 else np.nan
        yearago=latest-pd.DateOffset(years=1);yv=state.get(yearago,np.nan)
        rows.append({'at':at,'level':val,'release_change':val-previous,'period_growth':val/prior-1 if prior else np.nan,'yoy':val/yv-1 if yv else np.nan,'revision_mean':float(np.mean(changes)) if changes else 0.,'revision_count':len(changes)})
        previous=val
    return pd.DataFrame(rows)


def prepare(axis,out):
    out=Path(out);cache=out/'cache/axis_all_frame.pkl'
    if cache.exists():return pd.read_pickle(cache)
    x=pd.read_pickle(out/'cache/frame.pkl');f=x[(x.index.minute%15==0)&(x.warm==True)&(x.index>=asutc('2023-01-01'))].copy();del x
    blocks=[];audit=[];root=Path(axis)
    for p in sorted((root/'data/raw').rglob('*.csv')):
        if '/_meta/' in str(p) or p.name=='acm_daily.csv':continue
        rel=str(p.relative_to(root));stem=re.sub('[^A-Za-z0-9]+','_',str(p.relative_to(root/'data/raw')).replace('.csv',''));z=pd.read_csv(p);policy='';reason='';a=None
        if '/alfred/' in rel and p.name.endswith('_all_releases.csv'):
            a=vintage(z);policy='ALL_RECORDED_VINTAGES_PLUS_1D; REVISION_STATE_ASOF; NO_INTRADAY_RECEIPT'
        elif '/alfred/' in rel:
            reason='FIRST_RELEASE_ALREADY_USED_IN_MAIN; RELEASE_CALENDAR_LATEST_FIELDS_BLOCKED'
        elif '/cftc/' in rel:
            norm={re.sub('[^a-z0-9]','',c.lower()):c for c in z}
            datecol=next((norm[c] for c in ['releasedate'] if c in norm),None)
            oicol=next((norm[c] for c in ['openinterestall'] if c in norm),None)
            if datecol and oicol:
                a=pd.DataFrame({'at':pd.to_datetime(z[datecol],utc=True,errors='coerce')+pd.Timedelta(days=1)})
                for prefix in ['levmoneypositions','assetmgrpositions','noncommercialpositions','mmoneypositions','prodmercpositions','commercialpositions']:
                    lc=norm.get(prefix+'longall');sc=norm.get(prefix+'shortall')
                    if lc and sc:a[prefix+'_net_oi']=(pd.to_numeric(z[lc],errors='coerce')-pd.to_numeric(z[sc],errors='coerce'))/pd.to_numeric(z[oicol],errors='coerce').replace(0,np.nan)
                if len(a.columns)==1:reason='NO_SUPPORTED_POSITION_PAIR';a=None
                policy='CFTC_STORED_RULE_RELEASE_PLUS_1D; NOT_VERIFIED_HOLIDAY_OR_SHUTDOWN'
            else:reason='NO_RELEASE_DATE_OR_OI'
        else:
            dc=next((c for c in ['date_iso','date','DATE','month','Date'] if c in z),None)
            if not dc:reason='NO_DATE_COLUMN'
            else:
                obs=pd.to_datetime(z[dc],utc=True,errors='coerce',format='mixed');delta=obs.sort_values().drop_duplicates().diff().dt.total_seconds().div(86400).median()
                lag=4 if delta<3 else 30 if delta<14 else 62 if delta<60 else 130
                if '/yfinance/' in rel:
                    lag=1;a=pd.DataFrame({'at':obs+pd.Timedelta(days=lag)});c=pd.to_numeric(z.Close,errors='coerce')
                    a['return1']=c.pct_change(fill_method=None);a['return5']=c.pct_change(5,fill_method=None);a['return20']=c.pct_change(20,fill_method=None);a['vol20']=c.pct_change(fill_method=None).rolling(20).std();a['range']=(pd.to_numeric(z.High,errors='coerce')-pd.to_numeric(z.Low,errors='coerce'))/c
                    policy='CONTINUOUS_AUX_BAR_DATE_PLUS_1D; UNVERIFIED_ADJUSTMENT_AND_CONTRACT_ROLL'
                else:
                    cols=['value'] if 'value' in z else [c for c in z.select_dtypes(include='number') if c.lower() not in ['year','month','day','event'] and not c.startswith('GPRD_MA')]
                    if not cols:reason='NO_NUMERIC_SERIES'
                    else:
                        a=pd.DataFrame({'at':obs+pd.Timedelta(days=int(lag))})
                        for c in cols:
                            val=pd.to_numeric(z[c],errors='coerce');a[c+'_level']=val;a[c+'_diff']=val.diff();a[c+'_pct']=val.pct_change(fill_method=None).clip(-2,2)
                        policy=f'LATEST_SNAPSHOT_OR_FULL_SAMPLE_INDEX_PLUS_{lag}D_NOT_PIT'
        used=0;nc=0
        if a is not None:
            a=a.dropna(subset=['at']).sort_values('at').drop_duplicates('at',keep='last');a=a.replace([np.inf,-np.inf],np.nan)
            joined=pd.merge_asof(pd.DataFrame({'at':f.index}),a,on='at',direction='backward',tolerance=pd.Timedelta(days=180)).drop(columns='at');joined.index=f.index
            joined.columns=['fullaxis_'+stem+'_'+re.sub('[^A-Za-z0-9]+','_',c) for c in joined]
            # Do not train wholly unobserved columns; source exclusion is explicit.
            observed=joined.notna().sum();joined=joined[observed[observed>0].index];nc=len(joined.columns);used=int(joined.notna().any(axis=1).sum())
            if nc:blocks.append(joined)
            else:reason='NO_2023_2025_ASOF_COVERAGE'
        audit.append({'source':rel,'rows':len(z),'model_columns':nc,'covered_decisions':used,'policy':policy,'exclusion_reason':reason,'verified_receipt':False,'sha256_lf_normalized':hashlib.sha256(p.read_bytes()).hexdigest()})
    full=pd.concat(blocks,axis=1).astype('float32');full=full.loc[:,~full.columns.duplicated()]
    original_attrs=dict(f.attrs);f=f.join(full);f.attrs=original_attrs;f.attrs['macro_columns']=xcols=list(original_attrs['macro_columns'])+list(full)
    f.to_pickle(cache);pd.DataFrame(audit).to_csv(out/'audit/all_axis_source_usage.csv',index=False)
    dump(out/'audit/all_axis_feature_schema.json',{'extra_columns':len(full.columns),'total_macro_columns':len(xcols),'source_csvs_restored':len(audit),'source_csvs_with_extra_model_columns':sum(a['model_columns']>0 for a in audit),'not_PIT_certified':True,'excluded_annotation':'GPR event hindsight annotations and release_calendar latest_value/revision_to_latest NEVER predictors','missing_daily_ACM':'GitHub connector transport closed for 9.3MB acm_daily.csv; monthly ACM restored and used instead, daily not claimed restored'})
    print('ALL_AXIS_READY',len(f),len(full.columns),flush=True);return f


def train_fold(axis,out,fold):
    warnings.filterwarnings('ignore');out=Path(out);f=prepare(axis,out);m=pd.read_pickle(out/'cache/minute.pkl');l=pd.read_pickle(out/'cache/labels_60.pkl');tag,start,end=fold;start=asutc(start);end=asutc(end);cut=start-pd.Timedelta(days=90)
    fd=out/'all_axis_folds'/tag;fd.mkdir(parents=True,exist_ok=True)
    if (fd/'DONE.json').exists():return
    tr=f[l.long_R.notna()&l.short_R.notna()&(l.end_sec<cut.timestamp())&(f.index<cut)];innercut=tr.index.min()+(tr.index.max()-tr.index.min())*.55;inner=tr[l.loc[tr.index].end_sec<innercut.timestamp()];oo=tr[tr.index>=innercut];target=f[(f.index>=cut)&(f.index<end)];vm=target.index<start
    cards=[];model,pi,_=fit_unit('lightgbm','PMN',60,inner,oo,oo,l,fd/'inner.joblib',cards,'ALL_AXIS_INNER_OOF')
    model,_,pt=fit_unit('lightgbm','PMN',60,tr,oo,target,l,fd/'outer.joblib',cards,'ALL_AXIS_OUTER')
    r=np.where(pi[:,2]>=.5,l.loc[oo.index].long_R,l.loc[oo.index].short_R);meta=Meta().fit(meta_features(pi,oo),(r>0).astype(int));pred=np.c_[pt,meta.predict(meta_features(pt,target))]
    save(meta,fd/'meta.joblib',{'role':'ALL_AXIS_OOF_META','rows':len(oo),'execution_permitted':False});np.savez_compressed(fd/'predictions.npz',times=sec(target.index),pred=pred)
    selection=[];validation=m[(m.index>=cut)&(m.index<start)]
    for task in TASKS:
        gate,grid=choose(pred[vm],task,target[vm],validation,60);selection.append({'task':task,'gate':gate,'validation_grid':grid})
    dump(fd/'selection.json',selection);dump(fd/'fit_cards.json',cards);dump(fd/'DONE.json',{'trained':True,'train_rows':len(tr),'inner_rows':len(inner),'OOF_rows':len(oo),'train_label_end_sec':int(l.loc[tr.index].end_sec.max()),'train_cutoff_sec':int(cut.timestamp()),'inner_label_end_sec':int(l.loc[inner.index].end_sec.max()),'inner_cutoff_sec':int(innercut.timestamp())});print('ALL_AXIS_TRAINED',tag,len(tr),flush=True)


def replay(axis,out):
    out=Path(out);f=prepare(axis,out);m=pd.read_pickle(out/'cache/minute.pkl');mm=m[(m.index>=asutc(FOLDS[0][1]))&(m.index<asutc(FOLDS[-1][2]))];rows=[];rep=[]
    for task in TASKS:
        pieces=[]
        for tag,start,end in FOLDS:
            fd=out/'all_axis_folds'/tag;arr=np.load(fd/'predictions.npz');ix=pd.to_datetime(arr['times'],unit='s',utc=True);p=arr['pred'];test=(ix>=asutc(start))&(ix<asutc(end));it=next(x for x in json.loads((fd/'selection.json').read_text()) if x['task']==task)
            xx=f.reindex(ix[:64]);base=__import__('joblib').load(fd/'outer.joblib').predict(xx);mp=__import__('joblib').load(fd/'meta.joblib').predict(meta_features(base,xx));error=float(np.max(np.abs(np.c_[base,mp]-p[:64])));assert error<1e-10
            rep.append({'fold':tag,'task':task,'max_abs_difference':error,'REPRODUCED':True})
            pieces.append(score_signals(p[test],task,it['gate'],f.reindex(ix[test]),60))
        signals=pd.concat(pieces).sort_index();signals.to_pickle(out/'all_axis_signals'/f'{task}.pkl.gz')
        for cohort in ['full','archive_both']:
            sig=signals.copy()
            if cohort=='archive_both':sig.loc[~f.archive_both.reindex(sig.index).fillna(False),'side']=0
            for cm in [1,2,4]:
                tr,eq,ex=simulate(mm,sig,cost=2.*cm);met,dd=stats(tr,eq,ex,mm);tr.to_csv(out/'all_axis_trades'/f'{task}_{cohort}_c{cm}.csv.gz',index=False);dd.to_csv(out/'all_axis_daily'/f'{task}_{cohort}_c{cm}.csv.gz')
                rows.append({'experiment':'ALL_AXIS_LIGHTGBM_H60','task':task,'cohort':cohort,'cost_multiplier':cm,**met,'APPROVED':False,'INDEPENDENT_VALIDATED':False})
    pd.DataFrame(rows).to_csv(out/'all_axis_backtests.csv',index=False);pd.DataFrame(rep).to_csv(out/'all_axis_prediction_reproduction.csv',index=False);print('ALL_AXIS_BACKTESTED',len(rows),flush=True)

if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser();a.add_argument('--axis',required=True);a.add_argument('--out',required=True);a.add_argument('--prepare-only',action='store_true');a.add_argument('--fold');v=a.parse_args()
    for n in ['all_axis_folds','all_axis_trades','all_axis_daily','all_axis_signals']:(Path(v.out)/n).mkdir(exist_ok=True)
    if v.prepare_only:prepare(v.axis,v.out)
    elif v.fold:train_fold(v.axis,v.out,next(f for f in FOLDS if f[0]==v.fold))
    else:
        for fold in FOLDS:train_fold(v.axis,v.out,fold)
        replay(v.axis,v.out)
