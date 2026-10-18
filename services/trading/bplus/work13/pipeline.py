"""Integrated, purged chronological OOF/WFO research; immutable Work12 engine."""
import os
os.environ.setdefault('OMP_NUM_THREADS','1');os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
from pathlib import Path
import argparse,json,time,hashlib,warnings,sys
import numpy as np,pandas as pd,joblib
from sklearn.metrics import roc_auc_score,brier_score_loss
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from ..work12.data import sec,asutc
from ..work12.backtest import simulate,block_interval,multiple_search_penalty
from ..work12.pipeline import FOLDS
from .data import prepare,dump,macro_frame
from .labels import make
from .models import Bundle,Meta,meta_features,save

TASKS=['direction','net','triple','meta']
GROUPS=['P','PM','PN','PMN','R','H','PMN_core']
ALGOS=['linear','lightgbm'];HORIZONS=[30,60,240]


def flags(q):
    return {'IMPLEMENTED':True,'TRAINED':True,'BACKTESTED':True,'REPRODUCED':bool(q),'INDEPENDENT_VALIDATED':False,'APPROVED':False}


def score_signals(pred,task,gate,frame,h):
    # HOLD is an explicit learned action, not interpreted as model accuracy.
    if task=='direction':
        edge=np.abs(pred[:,2]-.5);side=np.where(pred[:,2]>=.5,1,-1);take=edge>=gate
    elif task=='net':
        side=np.where(pred[:,0]>=pred[:,1],1,-1);edge=np.maximum(pred[:,0],pred[:,1]);take=edge>gate
    elif task=='triple':
        side=np.where(pred[:,4]>=pred[:,5],1,-1);edge=np.maximum(pred[:,4],pred[:,5])-pred[:,3];take=edge>gate
    else:
        side=np.where(pred[:,2]>=.5,1,-1);edge=pred[:,6]-.5;take=edge>gate
    # Price risk and all selection masks use observed current/past inputs only.
    take&=np.isfinite(frame.atr.to_numpy())&(frame.atr.to_numpy()>0)
    return pd.DataFrame({'side':np.where(take,side,0),'stop':frame.atr.to_numpy()*1.5,'target':frame.atr.to_numpy()*3,'minutes':h,'days':0,'available_at':frame.index+pd.Timedelta(seconds=1)},index=frame.index)


def stats(tr,eq,extra,minute):
    # Trading-session rather than Sunday calendar-day aggregation. Include the
    # first day's P&L in returns and use lower partial moment for Sortino.
    last=np.flatnonzero(np.r_[minute.session.to_numpy()[1:]!=minute.session.to_numpy()[:-1],True])
    ds=eq.iloc[last];dollars=np.diff(np.r_[100000.,ds.to_numpy()]);r=dollars/np.r_[100000.,ds.to_numpy()[:-1]]
    sd=np.std(r,ddof=1) if len(r)>1 else 0.;down=np.sqrt(np.mean(np.minimum(r,0)**2));p=tr.net_usd.to_numpy() if len(tr) else np.array([])
    wins=p[p>0].sum();loss=-p[p<0].sum()
    return {'trades':len(tr),'net_usd':float(p.sum()),'gross_usd':float(tr.gross_points.sum()*2) if len(tr) else 0.,'gap_penalty_usd':float(tr.censor_penalty_points.sum()*2) if len(tr) else 0.,'transaction_cost_usd':float(tr.cost_points.sum()*2) if len(tr) else 0.,'profit_factor':float(wins/loss) if loss>0 else np.nan,'sharpe':float(np.sqrt(252)*r.mean()/sd) if sd>0 else 0.,'sortino':float(np.sqrt(252)*r.mean()/down) if down>0 else 0.,'max_drawdown_pct_initial':float(extra['max_drawdown_usd']/1000),'mean_trade_usd':float(p.mean()) if len(p) else 0.,'win_rate':float((p>0).mean()) if len(p) else 0.,'mean_hold_minutes':float(tr.holding_seconds.mean()/60) if len(p) else 0.,'equity_pnl_identity_error':float(eq.iloc[-1]-100000-p.sum()),**extra},pd.Series(dollars,index=ds.index)


def choose(pred,task,frame,minute,h):
    thresholds={'direction':[0.,.03,.06],'net':[0.,.05,.1],'triple':[0.,.05,.1],'meta':[0.,.03,.06]}[task]
    best=-1e99;chosen=thresholds[-1];records=[]
    for g in thresholds:
        s=score_signals(pred,task,g,frame,h);tr,eq,ex=simulate(minute,s,cost=2.)
        met,daily=stats(tr,eq,ex,minute)
        # Fixed economic objective on validation only: dollars less 25% drawdown.
        utility=met['net_usd']-.25*ex['max_drawdown_usd']
        records.append({'gate':g,'utility':utility,'trades':len(tr),'net_usd':met['net_usd']})
        if utility>best:best=utility;chosen=g
    # A predeclared HOLD option protects against selecting a known validation
    # loser. Sparse/zero test activity is reported as such, never as edge.
    if best<=0:chosen=1e6
    return chosen,records


def daily_predict(d,cut,target):
    cols=[c for c in d if c.startswith('d_') and c not in ['d_close','d_atr']]
    good=d.y5.notna()&(pd.to_datetime(d.end5,utc=True)<cut)&(d.index<cut)
    tr=d[good];imp=SimpleImputer(keep_empty_features=True);sc=StandardScaler();a=sc.fit_transform(imp.fit_transform(tr[cols]))
    model=Ridge(alpha=1000).fit(a,(tr.y5>0).astype(float));dates=pd.DatetimeIndex(target.daily_available_at)
    z=d.reindex(dates)[cols];pred=model.predict(sc.transform(imp.transform(z)))
    return np.clip(pred,0,1),{'model':model,'imp':imp,'sc':sc,'cols':cols},int(good.sum())


def fit_unit(algorithm,group,h,train,oof,test,labels,path,cards,role):
    # caller explicitly separates base-model fit and meta OOF fit intervals
    pc=train.attrs['price_columns'];mc=train.attrs['core_macro_columns'] if group=='PMN_core' else train.attrs['macro_columns'];nc=train.attrs['news_columns']
    cols=pc+(mc if group in ['PM','PMN','PMN_core'] else [])+(nc if group in ['PN','PMN','PMN_core'] else [])
    text=group in ['PN','PMN','PMN_core']
    model=Bundle(algorithm,cols,text).fit(train,labels.loc[train.index])
    po=model.predict(oof) if len(oof) else None;pt=model.predict(test)
    meta={'algorithm':algorithm,'group':group,'horizon':h,'role':role,'fit_rows':len(train),'fit_start':str(train.index.min()),'fit_feature_end':str(train.index.max()),'fit_label_end_sec':int(labels.loc[train.index].end_sec.max()),'features':cols,'text_vocabulary':'FIT_TRAIN_ONLY_192_TERMS' if text else False,'seed':131018,'heads':['two_barrier_net_R_regressors','direction_classifier','LONG_SHORT_HOLD_classifier'],'fit_seconds':model.seconds,'execution_permitted':False}
    save(model,path,meta);cards.append(meta)
    return model,po,pt


def train(data,repo,out):
    out=Path(out);m,d,x=prepare(data,repo,out);warnings.filterwarnings('ignore',message='X does not have valid feature names')
    # Every eligible 15m decision is used, no 20k uniform thinning. All 1m bars
    # supply features and execution. Readiness resets at each observed gap.
    f=x[(x.index.minute%15==0)&(x.warm==True)&(x.index>=asutc('2023-01-01'))].copy()
    labels={h:make(m,f,h) for h in HORIZONS}
    if not os.environ.get('WORK13_WORKER'):
        for h,l in labels.items():l.to_pickle(out/'cache'/f'labels_{h}.pkl')
    fitcards=[];foldrows=[];predmetrics=[]
    for tag,start,end in FOLDS:
        start=asutc(start);end=asutc(end);cut=start-pd.Timedelta(days=90)
        fd=out/'folds'/tag;fd.mkdir(parents=True,exist_ok=True)
        if (fd/'DONE.json').exists():
            fitcards+=json.loads((fd/'fit_cards.json').read_text());foldrows+=json.loads((fd/'fold_rows.json').read_text());predmetrics+=json.loads((fd/'metrics.json').read_text());print('RESUME',tag,flush=True);continue
        foldcards=[];fr=[];fm=[]
        for h in HORIZONS:
            l=labels[h];eligible=l.long_R.notna()&l.short_R.notna()
            tr=f[eligible&(l.end_sec<cut.timestamp())&(f.index<cut)].copy()
            innercut=tr.index.min()+(tr.index.max()-tr.index.min())*.55
            innertr=tr[l.loc[tr.index].end_sec<innercut.timestamp()].copy()
            oo=tr[tr.index>=innercut].copy()
            # terminal labels are mature before outer model cutoff
            valtest=f[(f.index>=cut)&(f.index<end)].copy();vm=valtest.index<start;tm=~vm
            validation_min=m[(m.index>=cut)&(m.index<start)];test_index=valtest.index[tm]
            dpoof,_,ni=daily_predict(d,innercut,oo)
            dpouter,do,no=daily_predict(d,cut,valtest)
            save(do,out/'models'/tag/f'daily_h{h}.joblib',{'fit_rows':no,'cutoff':str(cut),'target':'5day_daily_direction','role':'H_DAILY_EXPERT','execution_permitted':False});foldcards.append({'algorithm':'ridge_daily','group':'H','horizon':h,'fit_rows':no,'role':'DAILY_OUTER'});foldcards.append({'algorithm':'ridge_daily','group':'H','horizon':h,'fit_rows':ni,'role':'DAILY_INNER_OOF'})
            for algorithm in ALGOS:
                inner={};outer={};inner_models={};outer_models={}
                for group in ['P','PM','PN','PMN','PMN_core']:
                    model,po,unused=fit_unit(algorithm,group,h,innertr,oo,oo,l,out/'models'/tag/f'{algorithm}_{group}_{h}_inner.joblib',foldcards,'INNER_OOF_BASE')
                    inner[group]=po;inner_models[group]=model
                    model,_,pt=fit_unit(algorithm,group,h,tr,oo,valtest,l,out/'models'/tag/f'{algorithm}_{group}_{h}_outer.joblib',foldcards,'OUTER_BASE')
                    outer[group]=pt;outer_models[group]=model
                # Regime-specific experts: train conditional PMN heads on past
                # regimes; low sample experts fall back to global PMN explicitly.
                ri=inner['PMN'].copy();ro=outer['PMN'].copy();regmodels={}
                for reg in range(4):
                    ti=innertr[innertr.regime_id==reg];to=tr[tr.regime_id==reg]
                    if len(ti)>=500:
                        mi,_,ip=fit_unit(algorithm,'PMN',h,ti,oo,oo,l,out/'models'/tag/f'{algorithm}_R{reg}_{h}_inner.joblib',foldcards,'INNER_REGIME')
                        mask=oo.regime_id.to_numpy()==reg;ri[mask]=ip[mask]
                    if len(to)>=1000:
                        mo,_,op=fit_unit(algorithm,'PMN',h,to,oo,valtest,l,out/'models'/tag/f'{algorithm}_R{reg}_{h}_outer.joblib',foldcards,'OUTER_REGIME')
                        mask=valtest.regime_id.to_numpy()==reg;ro[mask]=op[mask];regmodels[reg]=mo
                inner['R']=ri;outer['R']=ro
                # Learned hybrid: horizon-consistent realizable barrier payoffs,
                # A/P price, PMN integration, R experts and purged daily forecasts.
                hi=np.c_[inner['P'],inner['PMN'],ri,dpoof,oo[['own_trend20','own_vol20','rth']].to_numpy()]
                ho=np.c_[outer['P'],outer['PMN'],ro,dpouter,valtest[['own_trend20','own_vol20','rth']].to_numpy()]
                hybrid=Meta().fit(hi,l.loc[oo.index,['long_R','short_R']].to_numpy(),True);hn=hybrid.predict(ho)
                # Hybrid class probabilities blend using learned nonnegative
                # skill weights estimated on OOF only (same objective horizon).
                yy=(l.loc[oo.index].long_R>=l.loc[oo.index].short_R).to_numpy(float)
                losses=np.array([np.mean((inner[g][:,2]-yy)**2) for g in ['P','PMN','R']]);w=np.exp(-20*losses);w/=w.sum()
                oh=sum(w[j]*outer[g] for j,g in enumerate(['P','PMN','R']));oh[:,:2]=hn
                # Stacking meta model training must be out of stacking fit. Use
                # a second chronological split within OOF for H meta labels.
                midpoint=oo.index.min()+(oo.index.max()-oo.index.min())*.5;left=(l.loc[oo.index].end_sec<midpoint.timestamp()).to_numpy();right=oo.index>=midpoint
                hg=Meta().fit(hi[left],l.loc[oo.index[left],['long_R','short_R']].to_numpy(),True)
                inner_losses=np.array([np.mean((inner[g][left,2]-yy[left])**2) for g in ['P','PMN','R']]);iw=np.exp(-20*inner_losses);iw/=iw.sum()
                ih=sum(iw[j]*inner[g] for j,g in enumerate(['P','PMN','R']));ih[:,:2]=hg.predict(hi)
                inner['H']=ih;outer['H']=oh
                save({'hybrid':hybrid,'weights':w,'daily':do},out/'models'/tag/f'{algorithm}_H_{h}.joblib',{'role':'OOF_HYBRID','rows':len(oo),'OOF_start':str(innercut),'OOF_label_end_before':str(cut),'weights':w.tolist(),'target':'two_executable_net_R_heads','execution_permitted':False});foldcards.append({'algorithm':algorithm,'group':'H','horizon':h,'role':'OOF_HYBRID','fit_rows':len(oo)})
                for group in GROUPS:
                    pi=inner[group];pt=outer[group];meta_mask=right if group=='H' else np.ones(len(oo),bool)
                    side=np.where(pi[:,2]>=.5,1,-1);returns=np.where(side==1,l.loc[oo.index].long_R,l.loc[oo.index].short_R)
                    meta=Meta().fit(meta_features(pi,oo)[meta_mask],(returns[meta_mask]>0).astype(int))
                    mp=meta.predict(meta_features(pt,valtest));pred=np.c_[pt,mp]
                    save(meta,out/'models'/tag/f'{algorithm}_{group}_{h}_meta.joblib',{'role':'PURGED_OOF_META_LABEL','rows':int(meta_mask.sum()),'cutoff':str(cut),'positive':'base_direction_trade_net_R>0','execution_permitted':False});foldcards.append({'algorithm':algorithm,'group':group,'horizon':h,'role':'OOF_META','fit_rows':int(meta_mask.sum())})
                    baseid=f'{algorithm}_{group}_h{h}';np.savez_compressed(fd/(baseid+'.npz'),times=sec(valtest.index),pred=pred)
                    np.savez_compressed(fd/(baseid+'_repro.npz'),times=sec(valtest.index[:64]),pred=pred[:64],hybrid_features=ho[:64] if group=='H' else np.empty((0,0)))
                    lv=l.reindex(test_index);valid=lv.direction.notna()
                    auc=roc_auc_score(lv.direction[valid],pt[tm,2][valid]) if valid.sum()>10 else np.nan
                    fm.append({'fold':tag,'algorithm':algorithm,'group':group,'horizon':h,'test_decisions':int(tm.sum()),'direction_auc':float(auc),'OOF_rows':len(oo),'train_rows':len(tr),'train_label_end_sec':int(l.loc[tr.index].end_sec.max()),'train_cutoff_sec':int(cut.timestamp()),'inner_label_end_sec':int(l.loc[innertr.index].end_sec.max()),'inner_cutoff_sec':int(innercut.timestamp()),'snapshot_assumptions':group in ['PM','PMN','R','H']})
                    for task in TASKS:
                        gate,grid=choose(pred[vm],task,valtest[vm],validation_min,h)
                        fr.append({'fold':tag,'candidate_id':baseid+'_'+task,'algorithm':algorithm,'group':group,'horizon':h,'task':task,'gate':gate,'validation_grid':grid,'validation_start':str(cut),'test_start':str(start),'test_end':str(end),'all_hold_selected':gate>1000})
                    print('TRAINED',tag,algorithm,group,h,'rows',len(tr),'auc',round(auc,4),flush=True)
        dump(fd/'fit_cards.json',foldcards);dump(fd/'fold_rows.json',fr);dump(fd/'metrics.json',fm);dump(fd/'DONE.json',{'status':'TRAINED','time':time.time()})
        fitcards+=foldcards;foldrows+=fr;predmetrics+=fm
    if not os.environ.get('WORK13_WORKER'):
        dump(out/'fit_cards.json',fitcards);dump(out/'selection.json',foldrows);pd.DataFrame(predmetrics).to_csv(out/'forecast_metrics.csv',index=False)
    return m,d,x,f


def replay(out,m,x,f):
    out=Path(out);rows=[];annual=[];regimes=[];selected=json.loads((out/'selection.json').read_text());groups={}
    for row in selected:groups.setdefault(row['candidate_id'],[]).append(row)
    first=asutc(FOLDS[0][1]);last=asutc(FOLDS[-1][2]);minute=m[(m.index>=first)&(m.index<last)]
    for cid,items in groups.items():
        pieces=[]
        for it in items:
            arr=np.load(out/'folds'/it['fold']/(cid.rsplit('_',1)[0]+'.npz'));idx=pd.to_datetime(arr['times'],unit='s',utc=True);p=arr['pred'];keep=(idx>=asutc(it['test_start']))&(idx<asutc(it['test_end']))
            frame=f.reindex(idx[keep]);sig=score_signals(p[keep],it['task'],it['gate'],frame,it['horizon']);pieces.append(sig)
        signals=pd.concat(pieces).sort_index();signals.to_pickle(out/'signals'/(cid+'.pkl.gz'))
        for cohort in ['full','archive_both']:
            sig=signals.copy()
            if cohort=='archive_both':sig.loc[~x.archive_both.reindex(sig.index).fillna(False),'side']=0
            for cm in [1,2,4]:
                path=out/'trades'/f'{cid}_{cohort}_c{cm}.csv.gz';tr,eq,ex=simulate(minute,sig,cost=2.*cm);met,dd=stats(tr,eq,ex,minute)
                if len(tr):
                    tr['regime']=x.regime_id.reindex(pd.to_datetime(tr.entry_time,utc=True),method='ffill').to_numpy();tr['entry_year']=pd.to_datetime(tr.entry_time,utc=True).dt.year
                tr.to_csv(path,index=False);dd.to_csv(out/'daily'/f'{cid}_{cohort}_c{cm}.csv.gz',header=['pnl_usd'])
                lo,hi=block_interval(dd.to_numpy(),seed=131018,repeats=600);pval=multiple_search_penalty(met['sharpe'],len(dd),len(groups)*2)
                rows.append({**{k:items[0][k] for k in ['candidate_id','algorithm','group','horizon','task']},'cohort':cohort,'cost_multiplier':cm,**met,'daily_block_CI_low':lo,'daily_block_CI_high':hi,'search_adjusted_p':pval,'all_hold_folds':sum(i['all_hold_selected'] for i in items),'INDEPENDENT_VALIDATED':False,'APPROVED':False})
                for y,vals in dd.groupby(dd.index.year):annual.append({'candidate_id':cid,'cohort':cohort,'cost_multiplier':cm,'year':y,'net_mtm_usd':vals.sum(),'sessions':len(vals),'account':'CONTINUOUS_ACCOUNT_NO_YEAR_RESET'})
                if len(tr):
                    for r,g in tr.groupby('regime'):regimes.append({'candidate_id':cid,'cohort':cohort,'cost_multiplier':cm,'regime':r,'trades':len(g),'net_usd':g.net_usd.sum(),'profit_factor':g.loc[g.net_usd>0,'net_usd'].sum()/max(1e-10,-g.loc[g.net_usd<0,'net_usd'].sum())})
        print('BACKTESTED',cid,flush=True)
    z=pd.DataFrame(rows);z.to_csv(out/'backtests.csv',index=False);pd.DataFrame(annual).to_csv(out/'annual.csv',index=False);pd.DataFrame(regimes).to_csv(out/'regimes.csv',index=False)
    paired=z.pivot(index=['algorithm','horizon','task','cohort','cost_multiplier'],columns='group',values='net_usd').reset_index()
    for a,b in [('PM','P'),('PN','P'),('PMN','PM'),('PMN','PN'),('R','PMN'),('H','PMN'),('PMN','PMN_core')]:paired[a+'_minus_'+b]=paired[a]-paired[b]
    paired.to_csv(out/'ablation.csv',index=False)
    return z


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--data',required=True);ap.add_argument('--repo',required=True);ap.add_argument('--out',required=True);ap.add_argument('--replay-only',action='store_true');a=ap.parse_args()
    out=Path(a.out)
    for name in ['models','folds','signals','trades','daily','audit']: (out/name).mkdir(parents=True,exist_ok=True)
    if a.replay_only:m,d,x=prepare(a.data,a.repo,out);f=x[(x.index.minute%15==0)&(x.warm==True)&(x.index>=asutc('2023-01-01'))]
    else:m,d,x,f=train(a.data,a.repo,out)
    z=replay(out,m,x,f);base=z[(z.cohort=='full')&(z.cost_multiplier==1)];dump(out/'summary.json',{'status':flags(False),'candidate_count':int(base.candidate_id.nunique()),'backtest_rows':len(z),'full_positive_1x':int((base.net_usd>0).sum()),'full_positive_4x':int(((z.cohort=='full')&(z.cost_multiplier==4)&(z.net_usd>0)).sum()),'approved_strategies':0,'independent_validated':0,'no_trades_at_base':int((base.trades==0).sum()),'fits_recorded':len(json.loads((out/'fit_cards.json').read_text())),'2025_holdout':False,'execution_permitted':False})

if __name__=='__main__':main()
