"""Reproducible expanding WFO research. All tuning precedes each test block."""
from pathlib import Path
import argparse,json,time,hashlib,sys,traceback,warnings
from dataclasses import dataclass
from importlib.metadata import version
import numpy as np
import pandas as pd
import joblib
from sklearn.metrics import roc_auc_score,log_loss,brier_score_loss
from sklearn.linear_model import Ridge
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from . import VERSION
from .data import *
from .models import Model,NewsModel,Gate,save,bounded_rows,FAMILIES,SEED
from .backtest import simulate,summarize,block_interval,multiple_search_penalty,daily_equity

FOLDS=[('2023H2','2023-07-01','2024-01-01'),('2024H1','2024-01-01','2024-07-01'),
       ('2024H2','2024-07-01','2025-01-01'),('2025H1','2025-01-01','2025-07-01'),('2025H2','2025-07-01','2025-12-13')]
THRESHOLDS=(.50,.53,.56)
WEIGHTS=(0.,.25,.5,.75,1.)
NAMES=('news_fed','news_inflation','news_jobs','news_tech','news_risk','news_tone','news_novelty','news_importance','news_source_fj','news_count','news_count15','news_age','coverage_fj','coverage_wb')
SPECS=[('A',h)for h in AH]+[('B',h)for h in (5,20)]+[('C',h)for h in (5,20)]

def dump(path,obj):
    def default(x):
        if isinstance(x,(np.integer,)):return int(x)
        if isinstance(x,(np.floating,)):return float(x)
        if isinstance(x,np.ndarray):return x.tolist()
        return str(x)
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    Path(path).write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=default)+'\n')

def prepare(data_root,repo,out):
    out=Path(out);cache=out/'cache';cache.mkdir(parents=True,exist_ok=True)
    rawfiles=sorted((Path(data_root)/'market').glob('*.csv'))+sorted((Path(data_root)/'news/history').glob('*.jsonl'))+[Path(repo)/p for p in AXIS_PATHS if(Path(repo)/p).is_file()]
    signature=hashlib.sha256((sha(Path(__file__).with_name('data.py'))+''.join(sha(p)for p in rawfiles)).encode()).hexdigest()
    if (cache/'signature.txt').exists()and(cache/'signature.txt').read_text()==signature:
        return tuple(pd.read_pickle(cache/(n+'.pkl'))for n in ('minute','daily','price','news','news5','axis'))
    root=Path(data_root);m,mi=load_minute(root/'market/nq_1min_2022_2025.csv');d,di=load_daily(sorted((root/'market').glob('daily*.csv')))
    x=price_frame(m,d);n,coverage=load_news(root/'news/history');nf=align_news(n,x.index,coverage);axis,sources=axis_frame(repo,x.index)
    # Daily target alignment is separate from A minute labels and only used to train/evaluate forecasts.
    for h in (5,20):
        x['by'+str(h)]=d['y'+str(h)].reindex(pd.DatetimeIndex(x.daily_available_at)).to_numpy()
        x['bend'+str(h)]=d['end'+str(h)].reindex(pd.DatetimeIndex(x.daily_available_at)).to_numpy()
    for name,value in zip(('minute','daily','price','news','news5','axis'),(m,d,x,n,nf,axis)):value.to_pickle(cache/(name+'.pkl'))
    manifest_data=manifest(root,repo,mi,di,coverage,sources);dump(out/'data_manifest.json',manifest_data)
    (cache/'signature.txt').write_text(signature)
    print('DATA_READY',len(m),len(d),len(x),len(n),'matched_both',int(nf.coverage_both.sum()),flush=True)
    return m,d,x,n,nf,axis

def columns(frame,family,kind):
    if family=='tcn':return [f'seq_{lag}_{n}'for lag in range(12)for n in ('ret1','range','body','log_volume')]
    if kind=='B':return [c for c in frame if c.startswith('d_')]
    return [c for c in frame if c.startswith(('ret','vol','ma_','rsi_','m15_','minute_'))and not c.endswith('warm')]+['atr','range','body','log_volume','hour_sin','hour_cos','rth','weekday']

def valid_train(frame,h,cutoff,kind):
    y=('by'if kind=='B'else'y')+str(h);end=('bend'if kind=='B'else'end')+str(h)
    return frame[y].notna()&(pd.to_datetime(frame[end],utc=True)<cutoff)&(frame.index<cutoff)

def fit_price(family,frame,kind,h,cutoff,predict_frame,path=None,limit=20000):
    y='y'+str(h);end='end'+str(h)
    good=frame[y].notna()&(pd.to_datetime(frame[end],utc=True)<cutoff)&(frame.index<cutoff)
    if kind=='A':good&=(frame.index>=asutc('2023-01-01'))
    train=bounded_rows(frame[good],limit if kind=='A'else 20000)
    if len(train)<200:raise ValueError('INSUFFICIENT_FIT_ROWS_'+kind+str(h))
    cols=columns(frame,family,kind);model=Model(family,cols).fit(train,(train[y]>0).astype(int))
    p=model.predict(predict_frame)
    meta={'family':family,'kind':kind,'horizon':h,'fit_rows':len(train),'fit_start':str(train.index.min()),'fit_feature_end':str(train.index.max()),
      'fit_label_end':str(pd.to_datetime(train[end],utc=True).max()),'cutoff_exclusive':str(cutoff),'features':cols,'seed':SEED,
      'fit_seconds':model.fit_seconds,'source_scope':'RETROSPECTIVE_WFO_NOT_INDEPENDENT','execution_permitted':False}
    assert pd.to_datetime(train[end],utc=True).max()<cutoff
    if path:save(model,path,meta)
    return model,p,meta

def news_numeric(nf,x):
    a=nf[list(NAMES)].astype(float).to_numpy();a[:,:11]=np.sign(a[:,:11])*np.log1p(np.abs(a[:,:11]))
    return np.c_[a,np.nan_to_num(x[['ret1','ret3','vol12','ma_distance','d_trend20','d_vol20']].to_numpy())]

def fit_news(x,nf,cutoff,h,kind,outpath=None):
    good=valid_train(x,h,cutoff,kind)&nf.coverage_any&(nf.news_count>0)
    train=bounded_rows(x[good],15000);idx=train.index
    if len(idx)<150 or len(pd.DatetimeIndex(idx).normalize().unique())<10:return None,np.repeat(.5,len(x)),{'status':'NOT_TRAINED_NO_ARCHIVE_COVERAGE','rows':len(idx)}
    y=('by'if kind=='B'else'y')+str(h);model=NewsModel().fit(news_numeric(nf.loc[idx],x.loc[idx]),nf.loc[idx].document,(train[y]>0).astype(int))
    prediction=model.predict(news_numeric(nf,x),nf.document)
    meta={'status':'TRAINED','rows':len(idx),'kind':kind,'horizon':h,'fit_start':str(idx.min()),'fit_end':str(idx.max()),'cutoff':str(cutoff),
      'vocabulary_fit':'TRAIN_ONLY','max_terms':128,'publication_delay_minutes':5,'receipt':'UNKNOWN_HISTORICAL_RESEARCH_ASSUMPTION','execution_permitted':False}
    if outpath:save(model,outpath,meta)
    return model,prediction,meta

def gate_x(pa,pb,x,nf=None):
    a=np.c_[pa,pb,np.abs(pa-.5),np.abs(pb-.5),pa*pb,np.nan_to_num(x[['ret3','vol12','ma_distance','d_trend20','d_vol20','rth']].to_numpy())]
    if nf is not None:a=np.c_[a,news_numeric(nf,x)]
    return a

def train_fold(fold,families,m,d,x,nf,out,limit=20000):
    tag,start,end=fold;start=asutc(start);end=asutc(end);cut=start-pd.Timedelta(days=90)
    idx=x.index[(x.index>=cut)&(x.index<end)&(x.warm==True)]
    before=x[(x.index>=asutc('2023-01-01'))&(x.index<cut)&(x.warm==True)]
    ootime=before.index.min()+(before.index.max()-before.index.min())*.6
    oof=before[(before.index>=ootime)].copy();oof=bounded_rows(oof,12000)
    target=x.loc[idx];pdir=Path(out)/'predictions'/tag;pdir.mkdir(parents=True,exist_ok=True)
    meta={'tag':tag,'train_cutoff':str(cut),'validation':[str(cut),str(start)],'test':[str(start),str(end)],'inner_oof_start':str(ootime),'families':{}}
    np.savez_compressed(pdir/'indices.npz',target=sec(idx),oof=sec(oof.index))
    # Shared text experts have their own train-only vocabularies. Inner predictions are also genuinely out of fit.
    shared={};newsmeta={}
    for kind,h in [('A',v)for v in AH]+[('B',v)for v in (5,20)]:
        key=kind+str(h);fm,npred,nmeta=fit_news(x,nf,cut,h,kind,Path(out)/'models'/tag/('news_'+key+'.joblib'))
        im,ipred,imeta=fit_news(x,nf,ootime,h,kind)
        shared['n_'+key]=npred[x.index.get_indexer(idx)];shared['o_n_'+key]=ipred[x.index.get_indexer(oof.index)]
        newsmeta[key]={'outer':nmeta,'inner':imeta}
    np.savez_compressed(pdir/'news.npz',**shared);meta['news']=newsmeta
    for family in families:
        cache=pdir/(family+'.npz')
        if cache.exists():meta['families'][family]=json.loads(cache.with_suffix('.json').read_text());print('RESUME',tag,family,flush=True);continue
        t=time.perf_counter();pred={};familymeta={'fits':[],'gates':{}}
        try:
            for h in AH:
                model,p,prov=fit_price(family,x[x.warm==True],'A',h,cut,target,Path(out)/'models'/tag/(family+'_A'+str(h)+'.joblib'),limit)
                pred['A'+str(h)]=p;familymeta['fits'].append(prov);pred['ood_A'+str(h)]=model.ood(target)
                _,op,oprov=fit_price(family,x[x.warm==True],'A',h,ootime,oof,None,limit)
                pred['o_A'+str(h)]=op;familymeta['fits'].append({**oprov,'role':'INNER_OOF_BASE_NOT_SAVED'})
            daily_target=d[d.index<end]
            for h in BH:
                model,dp,prov=fit_price(family,d,'B',h,cut,daily_target,Path(out)/'models'/tag/(family+'_B'+str(h)+'.joblib'))
                series=pd.Series(dp,index=daily_target.index)
                pred['B'+str(h)]=series.reindex(pd.DatetimeIndex(target.daily_available_at)).fillna(.5).to_numpy();familymeta['fits'].append(prov)
                if h in (5,20):
                    _,op,oprov=fit_price(family,d,'B',h,ootime,daily_target)
                    pred['o_B'+str(h)]=pd.Series(op,index=daily_target.index).reindex(pd.DatetimeIndex(oof.daily_available_at)).fillna(.5).to_numpy()
                    familymeta['fits'].append({**oprov,'role':'INNER_OOF_BASE_NOT_SAVED'})
            for h in (5,20):
                key='C'+str(h);oa=pred['o_A30'];ob=pred['o_B'+str(h)]
                usable=valid_train(oof,30,cut,'A')&valid_train(oof,h,cut,'B')
                # Utility is future direction payoff per initial ATR risk, not an arbitrary vote/weight.
                ua=np.sign(oa-.5)*oof.y30*oof.close/(1.5*oof.atr)
                ub=np.sign(ob-.5)*oof['by'+str(h)]*oof.close/(1.5*oof.d_atr)
                gx=gate_x(oa,ob,oof);y=(ua>ub).to_numpy()
                g=Gate().fit(gx[usable],y[usable]);w=g.predict(gate_x(pred['A30'],pred['B'+str(h)],target))
                pred['g_'+key]=w;pred[key]=np.where(w>=.5,pred['A30'],pred['B'+str(h)])
                # C news expert follows the selected price component; it cannot enter by itself.
                pred['n_'+key]=np.where(w>=.5,shared['n_A30'],shared['n_B'+str(h)])
                gm={'kind':'OOF_RISK_NORMALIZED_A_VS_B_GATE','fit_rows':int(usable.sum()),'inner_base_cutoff':str(ootime),'meta_labels_mature_before':str(cut),
                    'mean_A_weight_validation_test':float(w.mean()),'A_selection_fraction':float((w>=.5).mean()),'execution_permitted':False}
                save(g,Path(out)/'models'/tag/(family+'_'+key+'_gate.joblib'),gm);familymeta['gates'][key]=gm
                # For a D adapter on C, use bases which were OOF; do not reuse fitted C labels as independent base predictions.
                midpoint=oof.index.min()+(oof.index.max()-oof.index.min())*.5
                inner=valid_train(oof,30,midpoint,'A')&valid_train(oof,h,midpoint,'B')
                valid_meta=(oof.index>=midpoint)&usable
                if inner.sum()>=100:
                    crossgate=Gate().fit(gx[inner],y[inner]);ow=crossgate.predict(gx)
                    pred['o_'+key]=np.where(ow>=.5,oa,ob)
                    pred['o_n_'+key]=np.where(ow>=.5,shared['o_n_A30'],shared['o_n_B'+str(h)])
                    pred['o_valid_'+key]=np.asarray(valid_meta)
                    pred['o_pickA_'+key]=ow>=.5
                else:
                    pred['o_'+key]=np.repeat(.5,len(oof));pred['o_n_'+key]=np.repeat(.5,len(oof));pred['o_valid_'+key]=np.zeros(len(oof),dtype=bool)
                    pred['o_pickA_'+key]=np.ones(len(oof),dtype=bool)
            np.savez_compressed(cache,**pred);familymeta['seconds']=time.perf_counter()-t;dump(cache.with_suffix('.json'),familymeta)
            meta['families'][family]=familymeta;print('TRAINED',tag,family,'fits',len(familymeta['fits']),'seconds',round(familymeta['seconds'],2),flush=True)
        except Exception as exc:
            failure={'status':'FAILED','family':family,'fold':tag,'error':type(exc).__name__,'message':str(exc),'traceback':traceback.format_exc()}
            dump(pdir/(family+'.failed.json'),failure);meta['families'][family]=failure;print('FIT_FAILED',tag,family,str(exc),flush=True)
    # A separately trained risk head gives actual multi-day volatility/up/down forecasts.
    riskcols=['risk_'+n+str(h)for h in (5,20)for n in ('vol','up','down')];good=d[riskcols].notna().all(axis=1)&(pd.to_datetime(d.end20,utc=True)<cut)
    dc=columns(d,'ridge','B');imp=SimpleImputer(keep_empty_features=True);sc=StandardScaler();aa=sc.fit_transform(imp.fit_transform(d.loc[good,dc]))
    rr=Ridge(alpha=100).fit(aa,d.loc[good,riskcols].clip(lower=0));save((dc,imp,sc,rr),Path(out)/'models'/tag/'daily_risk_heads.joblib',{'targets':riskcols,'cutoff':str(cut),'rows':int(good.sum()),'label_end':'end20 < cutoff','risk_target':'positive-part future excursion; nonnegative volatility'})
    pd.DataFrame(np.maximum(0,rr.predict(sc.transform(imp.transform(daily_target[dc])))),index=daily_target.index,columns=riskcols).to_csv(pdir/'daily_risk_forecasts.csv')
    dump(pdir/'fold.json',meta);return meta

def train_task(task):
    fold,families,out,limit=task;cache=Path(out)/'cache'
    d=pd.read_pickle(cache/'daily.pkl');x=pd.read_pickle(cache/'price.pkl');nf=pd.read_pickle(cache/'news5.pkl')
    return train_fold(fold,families,None,d,x,nf,out,limit)

def train_all(folds,families,out,limit=20000,workers=2):
    from concurrent.futures import ProcessPoolExecutor,as_completed
    tasks=[(f,list(families),str(out),limit)for f in folds]
    with ProcessPoolExecutor(max_workers=workers)as pool:
        futures=[pool.submit(train_task,t)for t in tasks]
        for f in as_completed(futures):
            result=f.result();print('FOLD_COMPLETE',result['tag'],flush=True)

def label_target(frame,pred,key,oof=False):
    kind=key[0];h=int(key[1:])
    if kind=='A':return frame['y'+str(h)].to_numpy(),pd.to_datetime(frame['end'+str(h)],utc=True)
    if kind=='B':return frame['by'+str(h)].to_numpy(),pd.to_datetime(frame['bend'+str(h)],utc=True)
    pick=pred['o_pickA_'+key]if oof else pred['g_'+key]>=.5
    y=np.where(pick,frame.y30,frame['by'+str(h)])
    end=pd.to_datetime(np.where(pick,frame.end30,frame['bend'+str(h)]),utc=True)
    return y,end

def fit_adapter(key,pred,shared,frame,oof,nf,onf,foldmeta,outpath):
    cut=asutc(foldmeta['train_cutoff']);start=asutc(foldmeta['test'][0]);p=pred[key]
    n=pred['n_'+key]if key.startswith('C')else shared['n_'+key]
    op=pred['o_'+key];on=pred['o_n_'+key]if key.startswith('C')else shared['o_n_'+key]
    y,yend=label_target(frame,pred,key);oy,oend=label_target(oof,pred,key,True)
    mature=np.isfinite(y)&(yend<start)&(frame.index<start)
    valid=nf.coverage_any.to_numpy()&(nf.news_count.to_numpy()>0)
    ovalid=onf.coverage_any.to_numpy()&(onf.news_count.to_numpy()>0)&np.isfinite(oy)&(oend<cut)
    if key.startswith('C'):
        h=key[1:];pick=pred['g_'+key]>=.5;opick=pred['o_pickA_'+key]
        trainedA=foldmeta['news']['A30']['outer']['status']=='TRAINED';trainedB=foldmeta['news']['B'+h]['outer']['status']=='TRAINED'
        innerA=foldmeta['news']['A30']['inner']['status']=='TRAINED';innerB=foldmeta['news']['B'+h]['inner']['status']=='TRAINED'
        valid&=np.where(pick,trainedA,trainedB);ovalid&=np.where(opick,innerA,innerB)&pred['o_valid_'+key]
    else:
        valid&=foldmeta['news'][key]['outer']['status']=='TRAINED';ovalid&=foldmeta['news'][key]['inner']['status']=='TRAINED'
    vm=valid&mature
    cached=joblib.load(outpath)if Path(outpath).exists()and Path(outpath).with_suffix('.json').exists()else None
    cachedmeta=json.loads(Path(outpath).with_suffix('.json').read_text())if cached else None
    losses=cachedmeta['fixed_validation_logloss']if cached else {w:float(log_loss((y[vm]>0).astype(int),np.clip((1-w)*p[vm]+w*n[vm],.001,.999),labels=[0,1]))for w in WEIGHTS}if vm.sum()>=50 else {0.:0.}
    fixed=float(cached['fixed_weight'])if cached else min(losses,key=lambda w:(losses[w],w))
    gate=None;status='NOT_TRAINED_INSUFFICIENT_MATURE_NEWS_OOF'
    if cached:
        gate=cached['gate'];status=cachedmeta['dynamic_status']
    elif np.count_nonzero(ovalid)>=150:
        actual=(oy>0).astype(int)
        lp=-(actual*np.log(np.clip(op,.001,.999))+(1-actual)*np.log(np.clip(1-op,.001,.999)))
        ln=-(actual*np.log(np.clip(on,.001,.999))+(1-actual)*np.log(np.clip(1-on,.001,.999)))
        gate=Gate().fit(gate_x(op,on,oof,onf)[ovalid],(ln<lp)[ovalid]);status='TRAINED_FROM_OOF_PRICE_AND_TEXT_EXPERTS'
    weight=gate.predict(gate_x(p,n,frame,nf))if gate else np.zeros(len(frame))
    novelty=np.clip(nf.news_novelty.to_numpy()/np.maximum(nf.news_count.to_numpy(),1),0,1)
    weight*=novelty/(1+nf.news_age.to_numpy()/60);weight[~valid]=0.
    fw=np.where(valid,fixed,0.)
    methods={'P':p,'F':(1-fw)*p+fw*n,'D':(1-weight)*p+weight*n}
    meta={'fixed_weight':fixed,'fixed_validation_logloss':losses,'fixed_validation_mature_rows':int(vm.sum()),'dynamic_status':status,
      'dynamic_mature_oof_rows':int(np.count_nonzero(ovalid)),'news_unavailable_policy':'EXACT_PRICE_FALLBACK',
      'weight_basis':'causal OOF relative forecast-loss gate × novelty × freshness; importance/source/regime/prior-reaction are learned covariates',
      'scope':'historical publication+5min research assumption, NOT historical receipt','execution_permitted':False}
    if not cached:save({'gate':gate,'fixed_weight':fixed,'key':key},outpath,meta)
    return methods,{'F':fw,'D':weight,'P':np.zeros(len(p))},meta

def signals_for(frame,price_p,combined_p,key,threshold,entry=5,stop_multiple=1.5,pickA=None,mask=None):
    kind=key[0];h=int(key[1:]);owner=np.ones(len(frame),dtype=bool)if kind=='A'else np.zeros(len(frame),dtype=bool)if kind=='B'else np.asarray(pickA)
    side=np.where(combined_p>=threshold,1,np.where(combined_p<=1-threshold,-1,0))
    # News may reinforce an existing weak price setup, veto a conflict, never originate a setup.
    side[(np.abs(price_p-.5)<.005)|(np.sign(combined_p-.5)!=np.sign(price_p-.5))]=0
    if entry==15:side[frame.index.minute%15!=0]=0
    if mask is not None:side[~np.asarray(mask)]=0
    atr=np.where(owner,frame.atr,frame.d_atr);side[(~np.isfinite(atr))|(atr<=0)]=0
    keep=side!=0
    result=pd.DataFrame({'side':side[keep],'stop':atr[keep]*stop_multiple,'target':atr[keep]*stop_multiple*2,
       'minutes':np.where(owner,h if kind=='A'else 30,0)[keep],'days':np.where(owner,0,h)[keep],
       'available_at':frame.available_at.array[keep],'signal_generated_at':frame.available_at.array[keep],
       'contract':'MNQ_CONTINUOUS_NQ_PROXY','strategy_version':VERSION,'news_used':np.abs(combined_p[keep]-price_p[keep])>1e-12,
       'model_used':True,'execution_permitted':False},index=frame.index[keep])
    return result

def choose_threshold(m,frame,p,base,key,pick,news_active=None,price_threshold=None):
    results=[]
    for th in THRESHOLDS:
        effective=np.where(news_active,th,price_threshold)if news_active is not None else th
        s=signals_for(frame,base,p,key,effective,pickA=pick)
        tr,eq,extra=simulate(m,s)
        minimum=8 if key.startswith('B')else 25
        if len(tr)>=minimum:
            risk=np.abs(tr.entry-tr.stop)*2+4
            results.append((float(np.mean(tr.net_usd/risk)),float(tr.net_usd.sum()),-th,th,len(tr)))
    if not results:return .53,{'reason':'INSUFFICIENT_VALIDATION_TRADES_FIXED_053','trials':len(THRESHOLDS)}
    best=max(results);return best[3],{'reason':'VALIDATION_ONLY_SEQUENTIAL_MEAN_R_THEN_NET','mean_R':best[0],'net_usd':best[1],'trades':best[4],'trials':len(THRESHOLDS)}

def evaluate(folds,families,m,x,nf,out):
    out=Path(out);all_signals={};controlled={};adapter_rows=[];calibration=[];predmetrics=[];thresholds={}
    registry=[{'candidate_id':f'{family}_{kind}{h}_{policy}_e{entry}_s{stop:g}','family':family,'model':kind,'horizon':h,'policy':policy,
       'entry_minutes':entry,'stop_atr':stop,'target_atr':stop*2,'risk_limit_usd':1000,'contracts':1}
       for family in families for kind,h in SPECS for policy in ('P','F','D')for entry in (5,15)for stop in (1.5,2.)]
    chunkdir=out/'signal_chunks';chunkdir.mkdir(exist_ok=True)
    def chunk(signals):
        small=signals[['side','stop','target','minutes','days','available_at']]
        digest=hashlib.sha256(pd.util.hash_pandas_object(small,index=True).values.tobytes()).hexdigest();p=chunkdir/(digest+'.pkl')
        if not p.exists():small.to_pickle(p)
        return p
    for tag,start,end in folds:
        pdir=out/'predictions'/tag;fm=json.loads((pdir/'fold.json').read_text());ii=np.load(pdir/'indices.npz')
        frame=x.loc[pd.to_datetime(ii['target'],unit='s',utc=True)];oof=x.loc[pd.to_datetime(ii['oof'],unit='s',utc=True)]
        localnf=nf.loc[frame.index];onf=nf.loc[oof.index];shared=dict(np.load(pdir/'news.npz'))
        start=asutc(start);end=asutc(end);cut=asutc(fm['train_cutoff']);test=(frame.index>=start)&(frame.index<end);val=frame.index<start
        val_m=m[(m.index>=cut)&(m.index<start)]
        signal_test=frame.loc[test,['atr','d_atr','available_at']];signal_val=frame.loc[val,['atr','d_atr','available_at']]
        for family in families:
            fp=pdir/(family+'.npz')
            if not fp.exists():continue
            pred=dict(np.load(fp));family_thresholds={}
            selection=out/'selection'/tag/(family+'.json');cached=json.loads(selection.read_text())if selection.exists()else{}
            for kind,h in SPECS:
                key=kind+str(h);pick=pred['g_'+key]>=.5 if kind=='C'else None
                methods,weights,am=fit_adapter(key,pred,shared,frame,oof,localnf,onf,fm,out/'models'/tag/(family+'_'+key+'_news_adapter.joblib'))
                for policy,prob in methods.items():
                    active=weights[policy]>1e-12
                    if policy!='P'and not np.any(active[val]):
                        th=family_thresholds[key+'_P']['threshold'];reason={'reason':'NO_VALIDATION_NEWS_WEIGHT_EXACT_P_FALLBACK'}
                    elif key+'_'+policy in cached and (policy=='P'or cached[key+'_'+policy].get('fallback_version')=='P_THRESHOLD_WHEN_ZERO_WEIGHT'):
                        reason=dict(cached[key+'_'+policy]);th=reason.pop('threshold')
                    else:th,reason=choose_threshold(val_m,signal_val,prob[val],pred[key][val],key,pick[val]if pick is not None else None,
                        active[val]if policy!='P'else None,family_thresholds[key+'_P']['threshold']if policy!='P'else None)
                    family_thresholds[key+'_'+policy]={'threshold':th,**reason,'fallback_version':'P_THRESHOLD_WHEN_ZERO_WEIGHT'}
                    common_th=family_thresholds[key+'_P']['threshold']
                    ctl=signals_for(signal_test,pred[key][test],prob[test],key,common_th,5,1.5,pick[test]if pick is not None else None)
                    controlled.setdefault((family,key,policy),[]).append(chunk(ctl))
                    w=weights[policy][test];actual_coverage=localnf.coverage_any.to_numpy()[test];event=localnf.news_count.to_numpy()[test]>0
                    adapter_rows.append({'fold':tag,'family':family,'model':kind,'horizon':h,'policy':policy,'threshold':th,**am,
                       'test_mean_weight':float(w.mean()),'test_weight_p95':float(np.quantile(w,.95)),'test_nonzero_weight_fraction':float((w>1e-8).mean()),
                       'test_mean_weight_on_available_event':float(w[actual_coverage&event].mean())if np.any(actual_coverage&event)else 0,
                       'test_high_importance_weight':float(w[localnf.news_importance.to_numpy()[test]>=3].mean())if np.any(localnf.news_importance.to_numpy()[test]>=3)else 0,
                       'test_low_importance_weight':float(w[localnf.news_importance.to_numpy()[test]<3].mean())if np.any(localnf.news_importance.to_numpy()[test]<3)else 0})
                    y,yend=label_target(frame,pred,key);metric=test&np.isfinite(y)
                    if np.count_nonzero(metric)>10:
                        yy=(y[metric]>0).astype(int);pp=np.clip(prob[metric],.001,.999)
                        predmetrics.append({'fold':tag,'family':family,'model':kind,'horizon':h,'policy':policy,'n':len(yy),
                            'auc':float(roc_auc_score(yy,pp))if len(np.unique(yy))==2 else None,'brier':float(brier_score_loss(yy,pp)),
                            'logloss':float(log_loss(yy,pp,labels=[0,1])),'ood_A30_mean':float(pred['ood_A30'][test].mean())})
                        bins=pd.cut(pp,np.linspace(0,1,11),include_lowest=True)
                        for interval in bins.categories:
                            mask=bins==interval
                            if mask.sum():calibration.append({'fold':tag,'family':family,'key':key,'policy':policy,'bin':str(interval),'n':int(mask.sum()),'mean_probability':float(pp[mask].mean()),'up_frequency':float(yy[mask].mean())})
                    for entry in (5,15):
                        for stop in (1.5,2.):
                            cid=f'{family}_{key}_{policy}_e{entry}_s{stop:g}'
                            effective=np.where(active[test],th,common_th)if policy!='P'else th
                            s=signals_for(signal_test,pred[key][test],prob[test],key,effective,entry,stop,pick[test]if pick is not None else None)
                            all_signals.setdefault(cid,[]).append(chunk(s))
            dump(out/'selection'/tag/(family+'.json'),family_thresholds);thresholds[(tag,family)]=family_thresholds
            print('ADAPTERS_AND_VALIDATION',tag,family,flush=True)
    pd.DataFrame(adapter_rows).to_csv(out/'news_weights.csv',index=False)
    pd.DataFrame(predmetrics).to_csv(out/'forecast_metrics.csv',index=False);pd.DataFrame(calibration).to_csv(out/'calibration.csv',index=False)
    pd.DataFrame(registry).to_csv(out/'registry.csv',index=False)
    start=asutc(folds[0][1]);end=asutc(folds[-1][2]);replay=m[(m.index>=start)&(m.index<end)]
    signal_dir=out/'signals';signal_dir.mkdir(exist_ok=True);rows=[];annual=[];monthly=[];regimes=[];balanced=[]
    (out/'trades').mkdir(exist_ok=True);(out/'equity').mkdir(exist_ok=True)
    for index,cfg in enumerate(registry):
        cid=cfg['candidate_id'];chunks=all_signals.get(cid,[])
        s=pd.concat([pd.read_pickle(p)for p in chunks]).sort_index()if chunks else pd.DataFrame(columns=['side','stop','target','minutes','days','available_at'])
        s.to_pickle(signal_dir/(cid+'.pkl.gz'),compression={'method':'gzip','compresslevel':1,'mtime':0})
        for multiplier in (1,2,4):
            tr,eq,extra=simulate(replay,s,cost=2.*multiplier);r=summarize(tr,eq,extra)
            r.update(cfg);r['cost_multiplier']=multiplier
            r['completed_folds']=len(chunks);r['expected_folds']=len(folds);r['status']='BACKTESTED'if len(chunks)==len(folds)else'INCOMPLETE_FOLD_FAILURE'
            risk=(tr.entry-tr.stop).abs()*2+4*multiplier if len(tr)else pd.Series(dtype=float)
            r['mean_R']=float((tr.net_usd/risk).mean())if len(tr)else None
            day=daily_equity(eq);delta=day.diff();delta.iloc[0]=day.iloc[0]-100000
            r['daily_block_CI_net_low'],r['daily_block_CI_net_high']=block_interval(delta.to_numpy(),repeats=300)
            r['search_adjusted_p']=multiple_search_penalty(r['sharpe'],len(day),len(registry))
            r['sample_eligible']=len(tr)>=100 and len(chunks)==len(folds);r['edge_confirmed_in_retrospective']=bool(r['sample_eligible']and r['daily_block_CI_net_low']>0 and r['search_adjusted_p']<.05)
            rows.append(r)
            if multiplier==1:
                tr.to_csv(out/'trades'/(cid+'.csv.gz'),index=False,compression='gzip')
                pd.DataFrame({'equity_usd':day,'delta_usd':delta}).to_csv(out/'equity'/(cid+'.csv.gz'),compression='gzip')
                yearly=delta.groupby(pd.to_datetime(delta.index).year).agg(['sum','count','std'])
                for yr,v in yearly.iterrows():annual.append({'candidate_id':cid,'year':yr,'net_usd':v['sum'],'observed_days':int(v['count']),'daily_sd':v['std']})
                mm=delta.groupby(pd.to_datetime(delta.index).to_period('M')).sum()
                monthly.extend({'candidate_id':cid,'month':str(k),'net_usd':v}for k,v in mm.items())
                if len(tr):
                    etime=pd.DatetimeIndex(tr.entry_time);lookup=x.regime.reindex(etime-pd.Timedelta(minutes=1),method='ffill')
                    tr['regime']=lookup.to_numpy();tr['rth_entry']=(etime.tz_convert(ET).hour>=9)&(etime.tz_convert(ET).hour<16)
                    tr['news_event']=nf.news_count.reindex(etime-pd.Timedelta(minutes=1),method='ffill').to_numpy()>0
                    for typ in ('regime','rth_entry','news_event'):
                        for k,v in tr.groupby(typ):regimes.append({'candidate_id':cid,'breakdown':typ,'group':str(k),'trades':len(v),'net_usd':float(v.net_usd.sum()),'mean_usd':float(v.net_usd.mean())})
        # All P/F/D comparisons get exactly the same prior-activity coverage entry mask.
        keep=nf.coverage_both.reindex(s.index).fillna(False).to_numpy()
        bt,be,bx=simulate(replay,s.loc[keep],cost=2.)
        balanced.append({**cfg,**summarize(bt,be,bx),'cohort':'BOTH_CHANNELS_PRIOR_24H_ACTIVITY_NOT_VERIFIED_UPTIME'})
        if index%12==0:print('BACKTESTED',index+1,'/',len(registry),cid,flush=True)
    table=pd.DataFrame(rows);table.to_csv(out/'experiments.csv',index=False)
    table[table.cost_multiplier==1].sort_values(['sample_eligible','sharpe','mean_R'],ascending=False).to_csv(out/'leaderboard.csv',index=False)
    pd.DataFrame(annual).to_csv(out/'annual.csv',index=False);pd.DataFrame(monthly).to_csv(out/'monthly.csv',index=False)
    pd.DataFrame(regimes).to_csv(out/'regimes.csv',index=False);pd.DataFrame(balanced).to_csv(out/'balanced_ablation.csv',index=False)
    ctlrows=[];ctldays={}
    for (family,key,policy),chunks in controlled.items():
        ss=pd.concat([pd.read_pickle(p)for p in chunks]).sort_index();keep=nf.coverage_both.reindex(ss.index).fillna(False).to_numpy();ss=ss.loc[keep]
        tt,ee,ex=simulate(replay,ss,cost=2.);rr=summarize(tt,ee,ex);rr.update(family=family,key=key,policy=policy,threshold_policy='SAME_AS_PRICE_P',coverage='SAME_BOTH_PRIOR_ACTIVITY')
        dd=daily_equity(ee).diff();dd.iloc[0]=daily_equity(ee).iloc[0]-100000;ctldays[(family,key,policy)]=dd
        ctlrows.append(rr)
    for rr in ctlrows:
        dd=ctldays[(rr['family'],rr['key'],rr['policy'])]-ctldays[(rr['family'],rr['key'],'P')]
        rr['delta_vs_P_usd']=float(dd.sum());rr['paired_block_CI_delta_low'],rr['paired_block_CI_delta_high']=block_interval(dd.to_numpy())
    pd.DataFrame(ctlrows).to_csv(out/'controlled_news_ablation.csv',index=False)
    return table
