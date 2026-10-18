"""Isolated Axis/daily-only ablations, risk-head bounds and artifact reproduction."""
from pathlib import Path
import json,hashlib
import numpy as np
import pandas as pd
import joblib
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from .data import ET,asutc,sec,sha
from .models import Model,save,FAMILIES
from .pipeline import FOLDS,columns,fit_price,signals_for,dump
from .backtest import simulate,summarize,daily_equity,block_interval

def corrected_risk_heads(d,out):
    """Nonnegative positive-part excursions. Only these five heads are refit."""
    out=Path(out);cards=[]
    riskcols=['risk_'+n+str(h)for h in (5,20)for n in ('vol','up','down')]
    for tag,start,end in FOLDS:
        cut=asutc(start)-pd.Timedelta(days=90);good=d[riskcols].notna().all(axis=1)&(pd.to_datetime(d.end20,utc=True)<cut)
        dc=columns(d,'ridge','B');imp=SimpleImputer(keep_empty_features=True);sc=StandardScaler();a=sc.fit_transform(imp.fit_transform(d.loc[good,dc]))
        rr=Ridge(alpha=100).fit(a,d.loc[good,riskcols].clip(lower=0))
        meta={'targets':riskcols,'cutoff':str(cut),'rows':int(good.sum()),'label_end':'end20 < cutoff',
            'risk_target':'positive-part future excursion and nonnegative volatility; bounds corrected before final results','execution_permitted':False}
        path=out/'models'/tag/'daily_risk_heads.joblib'
        if path.exists():
            prior=out/'diagnostics'/(tag+'_risk_head_pre_bounds.joblib');prior.parent.mkdir(exist_ok=True);prior.write_bytes(path.read_bytes())
        save((dc,imp,sc,rr),path,meta)
        target=d[d.index<asutc(end)];pred=np.maximum(0,rr.predict(sc.transform(imp.transform(target[dc]))))
        pd.DataFrame(pred,index=target.index,columns=riskcols).to_csv(out/'predictions'/tag/'daily_risk_forecasts.csv')
        cards.append({**meta,'fold':tag,'minimum_prediction':float(pred.min())})
    dump(out/'risk_forecast_bounds.json',cards)

def axis_ablation(m,x,axis,out,variant='all21'):
    out=Path(out);xx=x.join(axis);chunks=[];metrics=[]
    core={'CPIAUCSL_first_release','PAYEMS_first_release','ICSA_first_release','DGS10','DGS2','VIXCLS','DTWEXBGS','T10YIE','BAMLH0A0HYM2','WALCL','NQ_209742'}
    if variant=='core11':axis=axis[[c for c in axis if c.removeprefix('axis_')in core]]
    suffix='_core11'if variant=='core11'else''
    for tag,start,end in FOLDS:
        start=asutc(start);end=asutc(end);cut=start-pd.Timedelta(days=90)
        test=xx[(xx.index>=start)&(xx.index<end)&(xx.warm==True)];train=xx[(xx.index<cut)&(xx.index>=asutc('2023-01-01'))&(xx.warm==True)&xx.y30.notna()&(pd.to_datetime(xx.end30,utc=True)<cut)]
        from .models import bounded_rows
        train=bounded_rows(train);cols=columns(xx,'lightgbm','A')+list(axis.columns)
        model=Model('lightgbm',cols).fit(train,(train.y30>0).astype(int))
        save(model,out/'models'/tag/('axis'+suffix+'_lightgbm_A30.joblib'),{'scope':'AXIS_EXTENSION_NOT_STRICT_PRICE_ONLY','rows':len(train),'label_end':str(pd.to_datetime(train.end30,utc=True).max()),'cutoff':str(cut),'features':cols,'availability':'see data_manifest axis_sources; some latest snapshots are NOT PIT'})
        p=model.predict(test);th=json.loads((out/'selection'/tag/'lightgbm.json').read_text())['A30_P']['threshold']
        chunks.append(signals_for(test,p,p,'A30',th))
        actual=test.y30.notna()
        from sklearn.metrics import roc_auc_score,brier_score_loss
        metrics.append({'fold':tag,'auc':roc_auc_score((test.y30[actual]>0).astype(int),p[actual]),'brier':brier_score_loss((test.y30[actual]>0).astype(int),p[actual]),'threshold':'SAME_AS_PRICE_ONLY','axis_feature_count':len(axis.columns)})
    s=pd.concat(chunks).sort_index();replay=m[(m.index>=asutc(FOLDS[0][1]))&(m.index<asutc(FOLDS[-1][2]))]
    rows=[]
    for k in (1,2,4):
        tr,eq,e=simulate(replay,s,cost=2.*k);rows.append({**summarize(tr,eq,e),'variant':'A30_PRICE_PLUS_AXIS','cost_multiplier':k})
        if k==1:tr.to_csv(out/'trades'/('AXIS_A30'+suffix+'.csv.gz'),index=False,compression='gzip');daily_equity(eq).to_csv(out/'equity'/('AXIS_A30'+suffix+'.csv.gz'),compression='gzip')
    pd.DataFrame(rows).to_csv(out/('axis_ablation'+suffix+'.csv'),index=False);pd.DataFrame(metrics).to_csv(out/('axis_forecast_metrics'+suffix+'.csv'),index=False)

def daily_prices(root):
    frames=[]
    for p in sorted((Path(root)/'market').glob('daily*.csv')):
        z=pd.read_csv(p);a=pd.DataFrame({'date':pd.to_datetime(z['날짜'])})
        for source,dest in [('시가','open'),('고가','high'),('저가','low'),('종가','close')]:a[dest]=pd.to_numeric(z[source].astype(str).str.replace(',',''),errors='coerce')
        frames.append(a)
    d=pd.concat(frames).drop_duplicates('date').sort_values('date').set_index('date')
    good=(d.high>=d[['open','close']].max(axis=1))&(d.low<=d[['open','close']].min(axis=1))&(d[['open','close','high','low']]>0).all(axis=1)
    return d[good]

def daily_only_ablation(data_root,d,out):
    """Daily-only P reference uses observed daily OHLC, conservatively stop-first.

    Because labels/receipt are uncertain, a daily signal cannot enter the daily
    session that already opened before next ET midnight. Next actual dated daily
    session start is modeled as prior date18ET and required AFTER availability.
    This coarse ablation is separate from the primary 1m-path B backtest.
    """
    out=Path(out);raw=daily_prices(data_root);start=asutc(FOLDS[0][1]);end=asutc(FOLDS[-1][2])
    opened=(raw.index-pd.Timedelta(days=1)+pd.Timedelta(hours=18)).tz_localize(ET).tz_convert('UTC')
    keep=(opened>=start)&(opened<end);raw=raw[keep];opened=opened[keep];rows=[]
    for family in FAMILIES:
        for horizon in (5,20):
            pending={}
            for tag,fs,fe in FOLDS:
                model=joblib.load(out/'models'/tag/(family+'_B'+str(horizon)+'.joblib'))
                f=d[(d.index>=asutc(fs))&(d.index<asutc(fe))];p=model.predict(f)
                th=json.loads((out/'selection'/tag/(family+'.json')).read_text())['B'+str(horizon)+'_P']['threshold']
                for at,prob,atr in zip(f.index,p,f.d_atr):
                    i=np.searchsorted(sec(opened),sec([at])[0],side='left')
                    side=1 if prob>=th else-1 if prob<=1-th else 0
                    if i<len(raw)and side and np.isfinite(atr)and opened[i]-at<=pd.Timedelta(days=4):pending[i]=(side,float(atr)*1.5)
            for multiplier in (1,2,4):
                cash=100000.;pos=0;entry_i=0;entry=stop=target=0.;eq=[];tr=[]
                for i,(date,b)in enumerate(raw.iterrows()):
                    third=pd.Timestamp(date.year,date.month,1)+pd.offsets.WeekOfMonth(week=2,weekday=4)
                    roll=date.month in (3,6,9,12)and third-pd.Timedelta(days=10)<=date<=third+pd.Timedelta(days=1)
                    if not pos and i in pending and not roll and cash>90000:
                        side,sp=pending[i]
                        if sp*2+4*multiplier<=1000:pos=side;entry=b.open;stop=entry-pos*sp;target=entry+pos*sp*2;entry_i=i
                    reason=None;exit_price=b.close
                    if pos:
                        if roll:reason='ROLL';exit_price=b.open
                        elif (b.low<=stop if pos==1 else b.high>=stop):reason='STOP_FIRST';exit_price=min(stop,b.open)if pos==1 else max(stop,b.open)
                        elif (b.high>=target if pos==1 else b.low<=target):reason='TARGET';exit_price=target
                        elif i-entry_i+1>=horizon:reason='MULTIDAY_TIME'
                        elif i==len(raw)-1:reason='END_DATA'
                        if reason:
                            net=pos*(exit_price-entry)*2-4*multiplier;cash+=net
                            tr.append({'entry_date':str(raw.index[entry_i].date()),'exit_date':str(date.date()),'side':pos,'entry':entry,'exit':exit_price,'net_usd':net,'holding_sessions':i-entry_i+1,'reason':reason});pos=0
                    eq.append(cash+(pos*(b.close-entry)*2 if pos else 0))
                a=np.asarray(eq);net=np.array([t['net_usd']for t in tr]);los=-net[net<0].sum()
                rows.append({'family':family,'model':'B_DAILY_ONLY_P','horizon':horizon,'cost_multiplier':multiplier,'trades':len(tr),'net_usd':float(net.sum()),'mean_trade_usd':float(net.mean())if len(net)else None,
                  'profit_factor':float(net[net>0].sum()/los)if los>0 else None,'max_drawdown_usd':float((np.maximum.accumulate(np.r_[100000,a])[1:]-a).max()),'mean_holding_sessions':float(np.mean([t['holding_sessions']for t in tr]))if tr else 0,
                  'scope':'DAILY_OHLC_COARSE_REFERENCE_NOT_PRIMARY_MINUTE_PATH','availability':'NEXT_ET_MIDNIGHT_THEN_NEXT_UNOPENED_SESSION_ASSUMPTION'})
                if multiplier==1:pd.DataFrame(tr).to_csv(out/'trades'/(family+'_B'+str(horizon)+'_daily_only.csv.gz'),index=False,compression='gzip')
    pd.DataFrame(rows).to_csv(out/'daily_only_ablation.csv',index=False)

def data_quality(data_root,m,d,out):
    raw=daily_prices(data_root);et=m.index.tz_convert(ET);date=et.tz_localize(None).normalize()+pd.to_timedelta((et.hour>=18).astype(int),unit='D')
    z=m.groupby(date).agg(minute_session_close=('close','last'),minute_rows=('close','size'))
    joined=z.join(raw.close.rename('daily_source_close')).dropna();joined['spread']=joined.minute_session_close-joined.daily_source_close
    joined.to_csv(Path(out)/'cross_source_daily_check.csv')
    report={'matched_dates':len(joined),'median_close_spread_points':float(joined.spread.median()),'p95_absolute_spread':float(joined.spread.abs().quantile(.95)),
      'minute_session_completeness_filter_for_diagnostic_only':False,'explanation':'Different continuous-source adjustment/session labels are unverified; the spread is NOT proof of a verified roll adjustment.',
      'daily_weekend_rows':int((raw.index.weekday>=5).sum()),'minute_missing_intervals_are_not_interpolated':True}
    dump(Path(out)/'cross_source_quality.json',report)

def reproduce(out,x,d):
    """Refit one actual final-fold A30 and B5 per model family; compare predictions."""
    out=Path(out);tag,start,end=FOLDS[-1];cut=asutc(start)-pd.Timedelta(days=90);rows=[]
    f=x[(x.index>=asutc(start))&(x.warm==True)].iloc[::50].head(256)
    for family in FAMILIES:
        for kind,h,frame,test in [('A',30,x[x.warm==True],f),('B',5,d,d[(d.index>=asutc(start))&(d.index<asutc(end))].head(64))]:
            original=joblib.load(out/'models'/tag/(family+'_'+kind+str(h)+'.joblib'))
            model,p,meta=fit_price(family,frame,kind,h,cut,test)
            diff=float(np.max(np.abs(p-original.predict(test))))
            rows.append({'family':family,'kind':kind,'horizon':h,'predictions':len(test),'max_abs_difference':diff,'PASS_REPRODUCED':diff<1e-9,
             'artifact_sha256':sha(out/'models'/tag/(family+'_'+kind+str(h)+'.joblib'))})
            print('REPRODUCED',family,kind,h,diff,flush=True)
    dump(out/'reproduction.json',rows)
    if not all(r['PASS_REPRODUCED']for r in rows):raise ValueError('REPRODUCTION_MISMATCH')

def final_refit(d,x,nf,out,asof='2026-10-18T00:00:00Z'):
    """Post-study fit on available matured labels. NOT the WFO-tested models.

    Final A uses available minute history to Dec2025; B can use matured daily
    labels to Oct2026. OOF ensemble/news gates are trained from prior outer-test
    predictions, which are legitimate OOF TRAINING inputs for this new version.
    They are no longer a test of the final-refit artifact.
    """
    from .pipeline import AH,BH,fit_news,gate_x,news_numeric,valid_train
    from .models import Gate,bounded_rows
    out=Path(out);dest=out/'models'/'final_refit';dest.mkdir(parents=True,exist_ok=True);cut=asutc(asof);cards=[]
    latest=x[x.warm==True].tail(1);dy=d[d.index<cut].tail(1)
    # Persist source-OOF training rows, not in-sample predictions from the refit models.
    indices=[];oofs={f:{}for f in FAMILIES};newsoof={}
    for tag,start,end in FOLDS:
        pdir=out/'predictions'/tag;ii=np.load(pdir/'indices.npz');ix=pd.to_datetime(ii['target'],unit='s',utc=True);keep=(ix>=asutc(start))&(ix<asutc(end))
        indices.extend(ix[keep]);nn=dict(np.load(pdir/'news.npz'))
        for key in ['A15','A30','A60','B5','B20']:newsoof.setdefault(key,[]).append(nn['n_'+key][keep])
        for family in FAMILIES:
            pp=dict(np.load(pdir/(family+'.npz')))
            for key in ['A15','A30','A60','B5','B20','C5','C20','g_C5','g_C20','n_C5','n_C20']:oofs[family].setdefault(key,[]).append(pp[key][keep])
    idx=pd.DatetimeIndex(indices);base=x.loc[idx];bnf=nf.loc[idx];newsoof={k:np.concatenate(v)for k,v in newsoof.items()}
    for family in FAMILIES:
        pred={k:np.concatenate(v)for k,v in oofs[family].items()}
        for kind,hs,frame,target in [('A',AH,x[x.warm==True],latest),('B',BH,d,dy)]:
            for h in hs:
                _,_,meta=fit_price(family,frame,kind,h,cut,target,dest/(family+'_'+kind+str(h)+'.joblib'))
                cards.append({**meta,'status':'FINAL_REFIT_TRAINED_NOT_BACKTESTED','benchmark_metrics_apply':False})
        for h in (5,20):
            key='C'+str(h);pa=pred['A30'];pb=pred['B'+str(h)]
            good=valid_train(base,30,cut,'A')&valid_train(base,h,cut,'B')
            ua=np.sign(pa-.5)*base.y30*base.close/(1.5*base.atr);ub=np.sign(pb-.5)*base['by'+str(h)]*base.close/(1.5*base.d_atr)
            subset=np.flatnonzero(good);subset=subset[np.linspace(0,len(subset)-1,min(20000,len(subset)),dtype=int)]
            g=Gate().fit(gate_x(pa,pb,base)[subset],(ua>ub).to_numpy()[subset])
            save(g,dest/(family+'_'+key+'_gate.joblib'),{'scope':'POST_STUDY_REFIT_FROM_OUTER_OOF_PREDICTIONS','rows':len(subset),'source_test_became_training':True,'performance_approved':False})
        for key in ['A15','A30','A60','B5','B20','C5','C20']:
            p=pred[key];n=pred['n_'+key]if key.startswith('C')else newsoof[key]
            if key.startswith('C'):
                h=int(key[1:]);pick=pred['g_'+key]>=.5;yy=np.where(pick,base.y30,base['by'+str(h)]);mature=np.where(pick,pd.to_datetime(base.end30,utc=True)<cut,pd.to_datetime(base['bend'+str(h)],utc=True)<cut)
            else:
                h=int(key[1:]);yy=base[('by'if key[0]=='B'else'y')+str(h)].to_numpy();mature=valid_train(base,h,cut,key[0])
            good=np.isfinite(yy)&np.asarray(mature)&bnf.coverage_any.to_numpy()&(bnf.news_count.to_numpy()>0)&(np.abs(n-.5)>1e-10)
            ids=np.flatnonzero(good);ids=ids[np.linspace(0,len(ids)-1,min(20000,len(ids)),dtype=int)]if len(ids)else ids
            gate=None
            if len(ids)>=150:
                actual=yy>0;lp=-(actual*np.log(np.clip(p,.001,.999))+(1-actual)*np.log(np.clip(1-p,.001,.999)))
                ln=-(actual*np.log(np.clip(n,.001,.999))+(1-actual)*np.log(np.clip(1-n,.001,.999)))
                gate=Gate().fit(gate_x(p,n,base,bnf)[ids],(ln<lp)[ids])
            # Keep the latest VALIDATION-selected F weight; no new test-based search.
            original=joblib.load(out/'models'/FOLDS[-1][0]/(family+'_'+key+'_news_adapter.joblib'))
            save({'gate':gate,'fixed_weight':original['fixed_weight'],'key':key},dest/(family+'_'+key+'_news_adapter.joblib'),
                 {'scope':'POST_STUDY_OOF_REFIT_NOT_BENCHMARKED','rows':len(ids),'F_weight_source':'UNCHANGED_LATEST_OUTER_VALIDATION','performance_approved':False})
        sel=out/'selection'/'final_refit';sel.mkdir(exist_ok=True)
        (sel/(family+'.json')).write_bytes((out/'selection'/FOLDS[-1][0]/(family+'.json')).read_bytes())
        print('FINAL_REFIT',family,flush=True)
    for kind,h in [('A',15),('A',30),('A',60),('B',5),('B',20)]:fit_news(x,nf,cut,h,kind,dest/('news_'+kind+str(h)+'.joblib'))
    riskcols=['risk_'+n+str(h)for h in (5,20)for n in ('vol','up','down')];good=d[riskcols].notna().all(axis=1)&(pd.to_datetime(d.end20,utc=True)<cut)
    dc=columns(d,'ridge','B');imp=SimpleImputer(keep_empty_features=True);sc=StandardScaler();a=sc.fit_transform(imp.fit_transform(d.loc[good,dc]));rr=Ridge(alpha=100).fit(a,d.loc[good,riskcols].clip(lower=0))
    save((dc,imp,sc,rr),dest/'daily_risk_heads.joblib',{'scope':'FINAL_REFIT_NOT_BACKTESTED','rows':int(good.sum()),'label_end':'end20 < asof'})
    dump(out/'final_refit_cards.json',{'asof':str(cut),'models':cards,'C_D_training':'genuine outer OOF predictions, now TRAINING data','performance_approved':False,'independent_validated':False,'execution_permitted':False})

def price_context_control(m,x,nf,out):
    """Predeclared LightGBM A30/B5/C5 content-expert ablation.

    Same event timing/metadata and OOF gate recipe, but remove text AND news
    numbers from the forecast expert; retain just its six prior-price covariates.
    This distinguishes an extra price-context learner from article content.
    """
    from sklearn.linear_model import LogisticRegression
    from .pipeline import fit_adapter,valid_train
    from .models import bounded_rows
    out=Path(out);cols=['ret1','ret3','vol12','ma_distance','d_trend20','d_vol20'];chunks={k:[]for k in ('A30_F','A30_D','B5_F','B5_D','C5_F','C5_D')}
    def expert(kind,h,cut):
        good=valid_train(x,h,cut,kind)&nf.coverage_any&(nf.news_count>0);train=bounded_rows(x[good],15000)
        if len(train)<150:return np.repeat(.5,len(x)),None
        scaler=StandardScaler();a=scaler.fit_transform(np.nan_to_num(train[cols].to_numpy()))
        lr=LogisticRegression(C=.08,max_iter=300).fit(a,(train[('by'if kind=='B'else'y')+str(h)]>0).astype(int))
        return lr.predict_proba(scaler.transform(np.nan_to_num(x[cols].to_numpy())))[:,1],(scaler,lr)
    for tag,start,end in FOLDS:
        pdir=out/'predictions'/tag;ii=np.load(pdir/'indices.npz');ix=pd.to_datetime(ii['target'],unit='s',utc=True);oi=pd.to_datetime(ii['oof'],unit='s',utc=True)
        frame=x.loc[ix];oof=x.loc[oi];nf0=nf.loc[ix];onf=nf.loc[oi];fm=json.loads((pdir/'fold.json').read_text());cut=asutc(fm['train_cutoff']);inner=asutc(fm['inner_oof_start'])
        shared={}
        for kind,h in [('A',30),('B',5)]:
            p,obj=expert(kind,h,cut);op,ob=expert(kind,h,inner);key=kind+str(h)
            shared['n_'+key]=p[x.index.get_indexer(ix)];shared['o_n_'+key]=op[x.index.get_indexer(oi)]
            if obj:save(obj,out/'models'/tag/('price_context_'+key+'.joblib'),{'features':cols,'cutoff':str(cut),'news_text_and_numbers':'EXCLUDED_FROM_EXPERT','scope':'MATCHED_CONTENT_ABLATION'})
        pp=dict(np.load(pdir/'lightgbm.npz'));pick=pp['g_C5']>=.5;opick=pp['o_pickA_C5']
        pp['n_C5']=np.where(pick,shared['n_A30'],shared['n_B5']);pp['o_n_C5']=np.where(opick,shared['o_n_A30'],shared['o_n_B5'])
        test=(ix>=asutc(start))&(ix<asutc(end));selection=json.loads((out/'selection'/tag/'lightgbm.json').read_text())
        for key in ('A30','B5','C5'):
            methods,weights,_=fit_adapter(key,pp,shared,frame,oof,nf0,onf,fm,out/'models'/tag/('context_control_'+key+'.joblib'))
            for policy in ('F','D'):
                ss=signals_for(frame.loc[test,['atr','d_atr','available_at']],pp[key][test],methods[policy][test],key,selection[key+'_P']['threshold'],
                    pickA=pick[test]if key=='C5'else None)
                mask=nf.coverage_both.reindex(ss.index).fillna(False).to_numpy();chunks[key+'_'+policy].append(ss.loc[mask])
    replay=m[(m.index>=asutc(FOLDS[0][1]))&(m.index<asutc(FOLDS[-1][2]))];full=pd.read_csv(out/'controlled_news_ablation.csv');rows=[]
    for key,parts in chunks.items():
        code,policy=key.split('_');ss=pd.concat(parts).sort_index();tr,eq,e=simulate(replay,ss,cost=2.)
        reference=full[(full.family=='lightgbm')&(full.key==code)&(full.policy==policy)].iloc[0]
        rows.append({'family':'lightgbm','key':code,'policy':policy,**summarize(tr,eq,e),'full_news_net_usd':reference.net_usd,
          'full_news_minus_context_control_usd':float(reference.net_usd-tr.net_usd.sum()),'scope':'EXPERT_CONTENT_REMOVED_SAME_EVENT_METADATA_GATE_AND_PRICE_THRESHOLD'})
    pd.DataFrame(rows).to_csv(out/'price_context_control.csv',index=False)

def elasticnet_baseline(m,x,d,out):
    """Mandatory sparse linear regression reference; no news or learned C claim."""
    from sklearn.linear_model import ElasticNet
    from scipy.special import expit
    from .models import bounded_rows
    from .pipeline import choose_threshold
    out=Path(out);chunks={'A30':[],'B5':[]};cards=[]
    for tag,start,end in FOLDS:
        start=asutc(start);end=asutc(end);cut=start-pd.Timedelta(days=90)
        target=x[(x.index>=cut)&(x.index<end)&(x.warm==True)]
        for kind,h,frame in [('A',30,x[x.warm==True]),('B',5,d)]:
            good=frame['y'+str(h)].notna()&(pd.to_datetime(frame['end'+str(h)],utc=True)<cut)&(frame.index<cut)
            if kind=='A':good&=frame.index>=asutc('2023-01-01')
            train=bounded_rows(frame[good]);cols=columns(frame,'ridge',kind);imp=SimpleImputer(keep_empty_features=True);sc=StandardScaler()
            aa=sc.fit_transform(imp.fit_transform(train[cols]));yy=train['y'+str(h)].to_numpy()
            model=ElasticNet(alpha=.00001,l1_ratio=.5,max_iter=3000,random_state=1218).fit(aa,yy)
            residual=max(float(np.std(yy-model.predict(aa))),1e-6)
            def predict(z):return expit(model.predict(sc.transform(imp.transform(z[cols])))/residual)
            if kind=='A':p=predict(target)
            else:p=pd.Series(predict(d[d.index<end]),index=d[d.index<end].index).reindex(pd.DatetimeIndex(target.daily_available_at)).fillna(.5).to_numpy()
            val=target.index<start;test=~val;key=kind+str(h)
            mm=m[(m.index>=cut)&(m.index<start)];th,reason=choose_threshold(mm,target.loc[val,['atr','d_atr','available_at']],p[val],p[val],key,None)
            chunks[key].append(signals_for(target.loc[test,['atr','d_atr','available_at']],p[test],p[test],key,th))
            meta={'kind':kind,'horizon':h,'fit_rows':len(train),'fit_start':str(train.index.min()),'fit_label_end':str(pd.to_datetime(train['end'+str(h)],utc=True).max()),'cutoff':str(cut),
              'alpha':.00001,'l1_ratio':.5,'features':cols,'residual_scale_train_only':residual,'validation_threshold':th,'execution_permitted':False}
            save((cols,imp,sc,model,residual),out/'models'/tag/('elasticnet_'+key+'.joblib'),meta);cards.append(meta)
    replay=m[(m.index>=asutc(FOLDS[0][1]))&(m.index<asutc(FOLDS[-1][2]))];rows=[]
    for key,parts in chunks.items():
        ss=pd.concat(parts).sort_index()
        for k in (1,2,4):
            tr,eq,e=simulate(replay,ss,cost=2.*k);rows.append({'baseline':'ELASTICNET_'+key,'cost_multiplier':k,**summarize(tr,eq,e)})
            if k==1:tr.to_csv(out/'trades'/('ELASTICNET_'+key+'.csv.gz'),index=False,compression='gzip');daily_equity(eq).to_csv(out/'equity'/('ELASTICNET_'+key+'.csv.gz'),compression='gzip')
    pd.DataFrame(rows).to_csv(out/'elasticnet_baselines.csv',index=False);dump(out/'elasticnet_fit_cards.json',cards)
    original=pd.read_csv(out/'baselines.csv');original=original[~original.baseline.str.startswith('ELASTICNET_')]
    pd.concat([original,pd.DataFrame(rows)],ignore_index=True).to_csv(out/'baselines.csv',index=False)
