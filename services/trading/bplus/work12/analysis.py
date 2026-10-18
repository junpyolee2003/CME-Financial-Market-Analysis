"""Comparable retrospective tables, frozen-model latency stress and reports."""
from pathlib import Path
import json,hashlib,html
import numpy as np
import pandas as pd
import joblib
from .data import align_news,asutc,sha
from .models import FAMILIES
from .pipeline import FOLDS,dump,news_numeric,gate_x,signals_for,columns
from .backtest import simulate,summarize,daily_equity,block_interval

def tables(out):
    out=Path(out);a=pd.read_csv(out/'experiments.csv');base=a[a.cost_multiplier==1].copy();stress=a[a.cost_multiplier==4]
    base=base.merge(stress[['candidate_id','sharpe','net_usd','profit_factor','mean_R']].rename(columns={c:'cost4_'+c for c in ['sharpe','net_usd','profit_factor','mean_R']}),on='candidate_id')
    base=base.sort_values(['sample_eligible','cost4_sharpe','sharpe'],ascending=False)
    base['exploratory_rank']=np.arange(len(base))+1;base.to_csv(out/'leaderboard.csv',index=False)
    stress_top=base[base.sample_eligible].drop_duplicates(['family','model','horizon']).head(5)
    stress_top.to_csv(out/'top_by_cost4_sharpe.csv',index=False)
    # With every net return negative, negative Sharpe can reward high variance
    # and early hard-lock. Present least losses too; neither list is a winner.
    if (base.net_usd>0).any():top=stress_top
    else:top=base[base.sample_eligible].sort_values('net_usd',ascending=False).drop_duplicates(['family','model','horizon']).head(5)
    if top.empty:top=base.sort_values('net_usd',ascending=False).drop_duplicates(['family','model','horizon']).head(5)
    top.to_csv(out/'top_candidates.csv',index=False)
    paired=pd.read_csv(out/'balanced_ablation.csv');paired[paired.trades>=100].sort_values('net_usd',ascending=False).drop_duplicates(['family','model','horizon']).head(5).to_csv(out/'conditional_cohort_candidates.csv',index=False)
    ctl=pd.read_csv(out/'controlled_news_ablation.csv');ctl.to_csv(out/'news_contribution.csv',index=False)
    rows=[]
    for _,c in base[base.model=='C'].iterrows():
        same=base[(base.family==c.family)&(base.entry_minutes==c.entry_minutes)&(base.stop_atr==c.stop_atr)&(base.policy==c.policy)]
        aa=same[(same.model=='A')&(same.horizon==30)];bb=same[(same.model=='B')&(same.horizon==c.horizon)]
        if len(aa)and len(bb):rows.append({'candidate_id':c.candidate_id,'family':c.family,'policy':c.policy,'horizon_B':c.horizon,
          'C_net_usd':c.net_usd,'A30_net_usd':aa.iloc[0].net_usd,'B_net_usd':bb.iloc[0].net_usd,'delta_vs_A_usd':c.net_usd-aa.iloc[0].net_usd,
          'delta_vs_B_usd':c.net_usd-bb.iloc[0].net_usd,'C_mean_R':c.mean_R,'A_mean_R':aa.iloc[0].mean_R,'B_mean_R':bb.iloc[0].mean_R,
          'C_trades':c.trades,'A_trades':aa.iloc[0].trades,'B_trades':bb.iloc[0].trades,'C_sharpe':c.sharpe,'A_sharpe':aa.iloc[0].sharpe,'B_sharpe':bb.iloc[0].sharpe})
    pd.DataFrame(rows).to_csv(out/'hybrid_improvement.csv',index=False)
    gates=[]
    for fold,start,end in FOLDS:
        indices=np.load(out/'predictions'/fold/'indices.npz')['target'];times=pd.to_datetime(indices,unit='s',utc=True);mask=(times>=asutc(start))&(times<asutc(end))
        for family in FAMILIES:
            card=json.loads((out/'predictions'/fold/(family+'.json')).read_text())
            pp=np.load(out/'predictions'/fold/(family+'.npz'))
            for key,g in card['gates'].items():
                frac=float((pp['g_'+key][mask]>=.5).mean())
                gates.append({'fold':fold,'family':family,'key':key,**g,'test_A_selection_fraction':frac,'degenerate_selection':frac in (0.,1.)})
    pd.DataFrame(gates).to_csv(out/'hybrid_gate_behavior.csv',index=False)
    return base,top

def frozen_news_replay(out,x,nf,model_frames,cfg,lag):
    """Apply a different assumed delivery lag to frozen experts/gates/thresholds."""
    out=Path(out);family=cfg['family'];key=cfg['model']+str(int(cfg['horizon']));policy=cfg['policy'];chunks=[];strata=[]
    for tag,start,end in FOLDS:
        pdir=out/'predictions'/tag;ii=np.load(pdir/'indices.npz');ix=pd.to_datetime(ii['target'],unit='s',utc=True)
        test=(ix>=asutc(start))&(ix<asutc(end));frame=x.loc[ix[test]];nframe=nf.loc[frame.index]
        pz=dict(np.load(pdir/(family+'.npz')));p=pz[key][test];pick=pz['g_'+key][test]>=.5 if key.startswith('C')else None
        n=np.repeat(.5,len(frame));trained=np.zeros(len(frame),dtype=bool)
        keys=['A30','B'+key[1:]]if key.startswith('C')else[key]
        for nk in keys:
            path=out/'models'/tag/('news_'+nk+'.joblib')
            selected=np.ones(len(frame),dtype=bool)if len(keys)==1 else pick if nk=='A30'else~pick
            if path.exists()and selected.any()and policy!='P':
                model=joblib.load(path);n[selected]=model.predict(news_numeric(nframe.loc[selected],frame.loc[selected]),nframe.loc[selected].document)
                trained[selected]=True
        adapter=joblib.load(out/'models'/tag/(family+'_'+key+'_news_adapter.joblib'))
        valid=trained&nframe.coverage_any.to_numpy()&(nframe.news_count.to_numpy()>0)
        weight=np.zeros(len(frame))
        if policy=='F':weight[valid]=adapter['fixed_weight']
        elif policy=='D'and adapter['gate']is not None:
            weight=adapter['gate'].predict(gate_x(p,n,frame,nframe))
            weight*=np.clip(nframe.news_novelty.to_numpy()/np.maximum(nframe.news_count.to_numpy(),1),0,1)/(1+nframe.news_age.to_numpy()/60)
            weight[~valid]=0
        combined=(1-weight)*p+weight*n
        select=json.loads((out/'selection'/tag/(family+'.json')).read_text());pth=select[key+'_P']['threshold'];th=select[key+'_'+policy]['threshold']
        effective=np.where(weight>1e-12,th,pth)
        chunks.append(signals_for(frame[['atr','d_atr','available_at']],p,combined,key,effective,int(cfg['entry_minutes']),float(cfg['stop_atr']),pick))
        macro=(nframe[['news_fed','news_inflation','news_jobs']].sum(axis=1).to_numpy()>0)
        techrisk=(nframe[['news_tech','news_risk']].sum(axis=1).to_numpy()>0)&~macro
        for label,mask in [('MACRO_CPI_JOBS_FED',macro),('TECH_ENERGY_GEOPOLITICS',techrisk),('OTHER',~macro&~techrisk)]:
            active=mask&valid
            strata.append({'candidate_id':cfg['candidate_id'],'fold':tag,'lag_minutes':lag,'event_group':label,'available_rows':int(active.sum()),
             'mean_weight':float(weight[active].mean())if active.any()else 0.,'p95_weight':float(np.quantile(weight[active],.95))if active.any()else 0.})
    return pd.concat(chunks).sort_index(),strata

def latency(out,m,x,news,coverage,top):
    out=Path(out);baseline=pd.read_csv(out/'leaderboard.csv');chosen=top.copy()
    # Always include canonical D for A/B/C, even if top5 are price-only.
    for model,h in [('A',30),('B',5),('C',5)]:
        q=baseline[(baseline.model==model)&(baseline.horizon==h)&(baseline.policy=='D')&(baseline.entry_minutes==5)&(baseline.stop_atr==1.5)].head(1)
        chosen=pd.concat([chosen,q]).drop_duplicates('candidate_id')
    replay=m[(m.index>=asutc(FOLDS[0][1]))&(m.index<asutc(FOLDS[-1][2]))];rows=[];strata=[]
    for lag in (0,5,15,30):
        nf=align_news(news,x.index,coverage,lag=lag)
        for _,cfg in chosen.iterrows():
            s,z=frozen_news_replay(out,x,nf,None,cfg,lag);strata.extend(z)
            for k in (1,2,4):
                tr,eq,e=simulate(replay,s,cost=2.*k);rows.append({'candidate_id':cfg.candidate_id,'lag_minutes':lag,'cost_multiplier':k,**summarize(tr,eq,e)})
            print('LATENCY_STRESS',lag,cfg.candidate_id,flush=True)
    new=pd.DataFrame(rows);path=out/'delay_sensitivity.csv'
    if path.exists():new=pd.concat([pd.read_csv(path),new]).drop_duplicates(['candidate_id','lag_minutes','cost_multiplier'],keep='last')
    new.to_csv(path,index=False)
    new=pd.DataFrame(strata);path=out/'importance_weights.csv'
    if path.exists():new=pd.concat([pd.read_csv(path),new]).drop_duplicates(['candidate_id','fold','lag_minutes','event_group'],keep='last')
    new.to_csv(path,index=False)

def inference_examples(out,x,d,nf):
    from .inference import predict
    out=Path(out);frame=x[(x.warm==True)&x.d_atr.notna()].tail(1);at=frame.index[0];da=pd.Timestamp(frame.daily_available_at.iloc[0]);daily=d.loc[[da]]
    names=set(columns(x,'ridge','A')+columns(x,'tcn','A')+[c for c in x if c.startswith('d_')])
    def scalar(v):return float(v)if pd.notna(v)else None
    data={'contract':'NQ_CONTINUOUS_PROXY','completed_bar_close':at.isoformat(),'available_at':frame.available_at.iloc[0].isoformat(),'daily_available_at':da.isoformat(),
      'price_features':{k:scalar(frame[k].iloc[0])for k in sorted(names)},'daily_features':{k:scalar(daily[k].iloc[0])for k in columns(d,'ridge','B')+columns(d,'tcn','B')},
      'scope':'HISTORICAL_FEATURE_REPLAY_NOT_LIVE_INPUT'}
    n=nf.loc[at];data['news']={'available_at':at.isoformat(),'archive_or_receipt_available':bool(n.coverage_any),**{k:float(n[k])for k in n.index if k.startswith('news_')and k!='news_state'},
       'coverage_fj':bool(n.coverage_fj),'coverage_wb':bool(n.coverage_wb),'document':n.document}
    dump(out/'feature_input.example.json',data);rows=[]
    for family in FAMILIES:
        for kind,h in [('A',30),('B',5),('C',5)]:
            for policy in ('P','F','D'):rows.append(predict(out/'models'/FOLDS[-1][0],family,kind,h,data,policy))
    dump(out/'inference_receipt.json',{'status':'EXECUTED','proposals':rows,'model_artifact_scope':'WFO_LAST_FOLD_EXPERTS_NOT_FINAL_REFIT','execution_permitted':False})
    return rows

def news_training_usage(out,x,nf,news):
    from .pipeline import valid_train
    from .models import bounded_rows
    from .data import sec
    rows=[];available=sec(news.published+pd.Timedelta(minutes=5))
    for tag,start,end in FOLDS:
        cut=asutc(start)-pd.Timedelta(days=90)
        for kind,h in [('A',15),('A',30),('A',60),('B',5),('B',20)]:
            good=valid_train(x,h,cut,kind)&nf.coverage_any&(nf.news_count>0);f=bounded_rows(x[good],15000)
            if not len(f):rows.append({'fold':tag,'key':kind+str(h),'supervised_rows':0,'unique_latest_text_articles':0,'articles_contributing_numeric_windows':0});continue
            times=sec(f.index);pos=np.searchsorted(available,times,side='right')-1;pos=pos[pos>=0]
            j=np.searchsorted(times,available,side='left');safe=np.minimum(j,len(times)-1)
            used=(j<len(times))&(times[safe]-available<=3600)
            rows.append({'fold':tag,'key':kind+str(h),'supervised_rows':len(f),'unique_latest_text_articles':len(np.unique(pos)),
              'articles_contributing_numeric_windows':int(used.sum()),'first_decision':str(f.index.min()),'last_decision':str(f.index.max()),
              'text_recipe':'latest available headline <=1600 chars; all available prior60m headlines contribute numeric topic/novelty features',
              'availability':'historical publication+5min assumption'})
    pd.DataFrame(rows).to_csv(Path(out)/'news_training_usage.csv',index=False)

def standalone_years(out,m,top):
    """Fixed-calendar capital-reset sensitivity, never stitched as actual account."""
    out=Path(out);rows=[]
    for _,cfg in top.iterrows():
        s=pd.read_pickle(out/'signals'/(cfg.candidate_id+'.pkl.gz'))
        for year in (2023,2024,2025):
            start=max(asutc(str(year)+'-01-01'),asutc(FOLDS[0][1]));end=min(asutc(str(year+1)+'-01-01'),asutc(FOLDS[-1][2]))
            mm=m[(m.index>=start)&(m.index<end)];ss=s[(s.index>=start)&(s.index<end)]
            for k in (1,2,4):
                tr,eq,e=simulate(mm,ss,cost=2.*k);rows.append({'candidate_id':cfg.candidate_id,'year':year,'cost_multiplier':k,
                   **summarize(tr,eq,e),'scope':'STANDALONE_YEAR_RESET_100K_CAPITAL_NOT_CONTINUOUS_ACCOUNT','partial_year':year!=2024})
    pd.DataFrame(rows).to_csv(out/'standalone_year_stability.csv',index=False)

def gap_decomposition(out):
    out=Path(out);rows=[]
    for _,cfg in pd.read_csv(out/'registry.csv').iterrows():
        t=pd.read_csv(out/'trades'/(cfg.candidate_id+'.csv.gz'),usecols=['gross_points','censor_penalty_points','cost_points','net_usd'])
        rows.append({'candidate_id':cfg.candidate_id,'trades':len(t),'observed_gross_points':float(t.gross_points.sum()),
          'research_censor_penalty_usd':float(t.censor_penalty_points.sum()*2),'research_cost_usd':float(t.cost_points.sum()*2),
          'reported_net_usd':float(t.net_usd.sum()),'same_trade_list_without_censor_penalty_usd':float((t.gross_points-t.cost_points).sum()*2),
          'scope':'DECOMPOSITION_ONLY_NOT_A_REPLAY_OR_VALID_RETURN; unknown gap path and different counterfactual risk halts remain'})
    pd.DataFrame(rows).to_csv(out/'data_gap_loss_decomposition.csv',index=False)

def conditional_costs(out,m,nf):
    out=Path(out);configs=pd.read_csv(out/'conditional_cohort_candidates.csv');rows=[]
    replay=m[(m.index>=asutc(FOLDS[0][1]))&(m.index<asutc(FOLDS[-1][2]))]
    for _,cfg in configs.iterrows():
        ss=pd.read_pickle(out/'signals'/(cfg.candidate_id+'.pkl.gz'));mask=nf.coverage_both.reindex(ss.index).fillna(False).to_numpy();ss=ss.loc[mask]
        for k in (1,2,4):
            tr,eq,e=simulate(replay,ss,cost=2.*k);rows.append({'candidate_id':cfg.candidate_id,'cost_multiplier':k,**summarize(tr,eq,e),
                 'scope':'POSTHOC_RANK_IN_PREDECLARED_MATCHED_ARCHIVE_COHORT; NOT_FULL_PERIOD_OR_INDEPENDENT'})
            if k==1:
                tr.to_csv(out/'trades'/('COHORT_'+cfg.candidate_id+'.csv.gz'),index=False,compression='gzip');daily_equity(eq).to_csv(out/'equity'/('COHORT_'+cfg.candidate_id+'.csv.gz'),compression='gzip')
    pd.DataFrame(rows).to_csv(out/'conditional_cohort_costs.csv',index=False)

def report(out):
    out=Path(out);base,top=tables(out);allrows=pd.read_csv(out/'experiments.csv');news=pd.read_csv(out/'controlled_news_ablation.csv');weights=pd.read_csv(out/'news_weights.csv')
    annual=pd.read_csv(out/'annual.csv');hybrid=pd.read_csv(out/'hybrid_improvement.csv');gates=pd.read_csv(out/'hybrid_gate_behavior.csv');manifest=json.loads((out/'data_manifest.json').read_text())
    fitcards=[json.loads(p.read_text())for p in(out/'predictions').glob('*/*.json')if p.name not in ('fold.json',)and not p.name.endswith('.failed.json')]
    pricefits=sum(len(c.get('fits',[]))for c in fitcards);failures=list((out/'predictions').glob('*/*.failed.json'))
    positive=int((base.net_usd>0).sum());stresspositive=int((base.cost4_net_usd>0).sum());robust=int(allrows.edge_confirmed_in_retrospective.sum())
    f=weights[weights.policy=='F'];d=weights[weights.policy=='D'];cimp=int(((hybrid.delta_vs_A_usd>0)&(hybrid.delta_vs_B_usd>0)).sum())
    summary={'version':'work12.multimodel.v1','status':{'IMPLEMENTED':True,'TRAINED':True,'BACKTESTED':True,'REPRODUCED':all(r['PASS_REPRODUCED']for r in json.loads((out/'reproduction.json').read_text())),
      'INDEPENDENT_VALIDATED':False},'families':list(FAMILIES),'price_daily_actual_fit_calls':pricefits,'research_configurations':len(base),'cost_scenario_rows':len(allrows),
      'model_failure_records':len(failures),'positive_at_1x':positive,'positive_at_4x':stresspositive,'retrospective_edge_screen_pass_rows':robust,
      'fixed_news_zero_weight_fits':int((f.fixed_weight==0).sum()),'fixed_news_total_fits':len(f),'dynamic_adapters_trained':int(d.dynamic_status.str.startswith('TRAINED').sum()),
      'controlled_news_positive_delta':int(((news.policy!='P')&(news.delta_vs_P_usd>0)).sum()),'controlled_news_positive_CI_delta':int(((news.policy!='P')&(news.paired_block_CI_delta_low>0)).sum()),
      'hybrid_better_net_than_both':cimp,'hybrid_total_comparisons':len(hybrid),'degenerate_C_gate_folds':int(gates.degenerate_selection.sum()),
      'approved_models':0,'approved_strategies':0,'execution_permitted':False,'official_acceptance':'22 PASS_TESTED + 1 ACCEPTED_BY_POLICY =23/25 unchanged',
      'stages':[80,100,100,80,100,20,45],'axes':[80,85.33333333333333,45],'independent_scope':'2025 previously inspected; expanding WFO retrospective, NOT pristine OOS',
      'cost':'2 points/$4 roundtrip base = $2 commission + $1 one-tick-per-side slippage + $1 research spread allowance; 2x/4x stress',
      'capital':'new research $100000, one contract, $1000 risk cap/day loss, $10000 hard loss; original Work10 .001 policy unchanged',
      'top_exploratory_candidates':top.replace({np.nan:None}).to_dict('records')}
    dump(out/'summary.json',summary)
    show=['candidate_id','trades','net_usd','profit_factor','mean_R','sharpe','cost4_net_usd','cost4_sharpe','max_drawdown_pct_initial']
    text='# Work12 — 실제 다중 모델 학습·순차 백테스트 결과\n\n'
    text+='9개 모델군을 실제 학습하고 A/B/C × P/F/D × horizon·진입 주기·ATR 보호 설정을 비교했다. **모든 결과는 연구용 연속 NQ→MNQ 포인트 환산이며 실제 MNQ 체결 실적이 아니다. 2025년은 기노출 자료이고 독립 검증/운영 승인은0이다.**\n\n'
    text+=f'실제 가격·일봉/OOF fit {pricefits}회, 전략 설정 {len(base)}개, 비용 시나리오 {len(allrows)}개. 1배 비용 순이익 양수 {positive}개, 4배 비용 양수 {stresspositive}개. 학습 실패 기록 {len(failures)}개.\n\n'
    text+='## 상위 탐색 후보 (수익성 승인 아님)\n\n전체가 손실이면 음의 Sharpe가 높은 변동성/조기 hard-lock을 좋게 보이게 할 수 있어, 아래에는 거래100건 이상·기본 비용 손실이 가장 작은 최대5개를 표시한다. 원래4배 비용 Sharpe 순위는 top_by_cost4_sharpe.csv와 전체 leaderboard.csv에 함께 보존한다. 두 정렬 모두 평가 결과를 본 사후 탐색이며 검증된 승자를 만들지 않는다.\n\n'
    text+=top[show].to_markdown(index=False,floatfmt='.4f')+'\n\n'
    text+='## 실제 데이터와 가용 시점\n\n'
    text+=f"- 1분봉 {manifest['minute']['rows_valid']:,}개, 일봉 {manifest['daily']['rows']:,}개. 완료된 연속5/15분봉만 생성하고 분봉을 보간하지 않았다. 일봉중복 {manifest['daily']['duplicates_removed']:,}개와 오류 {manifest['daily']['invalid_rows']}개를 제거했다.\n"
    text+='- 역사 뉴스74,702건. WalterBloomberg의2023년 자료는1건뿐이고 FinancialJuice는2025-03부터다. 과거24시간에 실제로 관측된 채널 기사만으로 coverage 입력을 만들며 미래에 그날 기사가 나왔다는 사실을 앞당겨 사용하지 않는다. 이 마스크도 수집기 가동/완전한 무뉴스 증명은 아니다.\n'
    text+='- 74,702건 전부를 감독학습 표본으로 사용했다는 뜻이 아니다. 가격과 겹치는 구간의 성숙 라벨만 사용하고 expert fit당 최대15,000개 결정 행을 표본화한다. 최근 기사1건의 제한된 TF-IDF와 과거60분 전체 기사의 수치 요약을 쓴다. news_training_usage.csv에 실제 고유 기사/행 수를 기록했다.\n'
    text+='- 2026년10월 채팅·사진은 가격 학습 기간과 겹치지 않아 감독학습에 사용하지 않았다. 개인 식별 정보는 입력 피처/보고서에 넣지 않았다. FNSPID·사전학습 FinBERT는 NOT_AVAILABLE.\n'
    text+='- 뉴스는 게시+5분을 기본 모의 가용 시각으로 사용하고0/5/15/30분을 스트레스했다. 역사 실수신 시각을 확보했다고 주장하지 않는다. 일봉은 다음 ET 자정, ALFRED first-release는 vintage+1일, 일부 시장/거시 최신 snapshot은4일 지연의 별도 Axis 확장으로 처리했다. 최신 snapshot 확장은 PIT 검증 결과가 아니다.\n\n'
    text+='## 모델·검증·리스크\n\n'
    text+='- A:5/15분 기술·12개 과거5분 관측·실제1분 입력,15/30/60분 레이블. B:1999년부터의 완료 일봉을 학습해1/3/5/10/20일 방향, 별도6개5/20일 변동성·상하방 positive-part 위험 헤드를 실제 추론한다. B 본 실험은5/20세션 보유 계획과1분봉 체결을 사용한다. 일봉 단독 ablation은 더 거친 별도 기준이다.\n'
    text+='- C: 가격 A30/B5 또는B20의 진짜 OOF 예측과 ATR 위험당 실현 방향 효용으로 선택기를 학습한다. C의 뉴스 D를 학습할 때도 meta 단계의 시간 분리 예측을 사용한다. 같은fold 정답으로 fit한 예측을 OOF라고 부르지 않는다.\n'
    text+='- 5개 expanding WFO test:2023H2/2024H1/H2/2025H1/H2. 각90일 validation, 학습 label_end<cutoff, horizon-aware purge. 모든 imputer/scaler/TF-IDF는 해당 학습 입력만 fit. 가격 모델별 최대20,000개 시간 균등 표본으로 CPU 예산을 고정했다.2022말은 초기 이력, 2023~2025는 분봉 평가 범위이며 부분 연도를 온전한 연도로 해석하지 않는다.\n'
    text+='- 완성 봉+1초 신호→아직 시작되지 않은 다음 실제1분봉 시가. stop-first, 갭, 세션 손실·최대손실·1계약·위험 cap·포지션 중복을 적용한다. 알 수 없는 봉 공백이 생기면 실제 다음 open과 별도 보수적 penalty를 기록하며 숨은 가격의 손절 체결을 만들어내지 않는다. 롤 식별자는 없으므로 분기 만기 주변의 넓은 사전 선언 window를 차단한다. 실제 거래 계약/호가/롤 보정 확인은 남아 있다.\n'
    text+='- 원본 Work10과 동결 Forward는 수정하지 않았다. Work10 비교는 원본 SMA-seeded EMA/ATR/BB 후보+확인 규칙의 새 공통1분 실행 재생이며 원본 SQLite 재무 이력 전체를 재현했다는 주장이 아니다. 새 Work12의1,000달러 위험 cap은 Work10의100달러 기본 연구 cap과 버전이 다르다.\n\n'
    text+='## 뉴스의 순증분과 하이브리드\n\n'
    text+=f'- F 고정 가중치0 선택 {summary["fixed_news_zero_weight_fits"]}/{len(f)}. D 학습 완료 {summary["dynamic_adapters_trained"]}/{len(d)}; 학습/뉴스가 없거나 weight0이면 확률과 임계값 모두 정확히P로 폴백한다.\n'
    text+=f'- 같은 P 임계값·같은 두 채널 과거활동 coverage로 비교한 F/D 중 순이익 차이 양수 {summary["controlled_news_positive_delta"]}개, paired5일 블록 CI 하한 양수 {summary["controlled_news_positive_CI_delta"]}개. 다중 탐색된 서로 의존적인 비교이므로 개별 유의성이 독립적인 뉴스 우위를 확정하지 않는다. 거래 수/평균손익/노출과 함께 controlled_news_ablation.csv를 확인한다.\n'
    text+=f'- C가 해당 A와B 모두보다 순손익이 높은 비교 {cimp}/{len(hybrid)}. C 선택기가 한쪽만 선택한 fold {summary["degenerate_C_gate_folds"]}개는 독립 결합 효과가 입증된 것으로 세지 않는다. hybrid_improvement.csv에 양쪽 대비 손익·Sharpe·mean R·거래 수를 보존했다.\n\n'
    paired=pd.read_csv(out/'balanced_ablation.csv');summary['matched_cohort_positive_at_1x']=int((paired.net_usd>0).sum());summary['matched_cohort_total']=len(paired)
    summary['main_negative_at_1x']=int((base.net_usd<0).sum());summary['top_presentation']='ALL_NEGATIVE_LEAST_BASE_COST_LOSS; COST4_SHARPE_ALSO_PRESERVED'
    text+=f'같은 두 채널 과거활동 구간에 진입을 제한한 별도 분석에서는 {summary["matched_cohort_positive_at_1x"]}/{len(paired)}개가 기본 비용 양수다. 대부분2025년3월 이후의 제한된 coverage 구간이며 주계정 전체기간 성능으로 일반화하지 않는다. conditional_cohort_candidates.csv와 별도 비용 스트레스를 제공한다.\n\n'
    text+='C의 학습 목표는 ATR 위험당 방향성 종단 수익으로 실제 barrier/비용/공백 penalty 전체와 같지 않다. 학습이 됐다는 사실과 순차 실행 개선은 별개다. 뉴스 전문가도 가격 문맥을 사용하므로 price_context_control.csv의 대조 없이 기사 내용의 순수 기여라고 해석하지 않는다.\n\n'
    text+='## 안정성·통계 한계와 이관\n\n'
    text+='연도/월별 MTM 손익, 국면·RTH·뉴스 이벤트별 거래,1/2/4배 비용, calibration/OOD,5일 블록 부트스트랩을 제공한다. 탐색 보정은 보수적인 Bonferroni 단측 Sharpe 근사이며 정확한 DSR이라고 주장하지 않는다. 수익성 양수만으로 승인하지 않는다. 일별/시장 국면 의존성·조정 가격·실수신 로그 부재·선택 편향을 반영한 새로운 Forward 검증이 필요하다.\n\n'
    text+='주 계정은 기간 전체에서 손실 한도를 유지하므로 hard lock 이후 다음 연도 거래0이 나올 수 있다. standalone_year_stability.csv는 상위 탐색 후보만 매년10만달러로 새로 시작하는 민감도이며 주 계정의 실제 연속 수익으로 합산하지 않는다.2023H2와2025말은 부분 연도다. price_context_control.csv는 대표 LightGBM의 뉴스 전문가를 가격 문맥만으로 바꾼 대조로, 별도 가격 학습기 효과를 기사 내용의 효과로 잘못 해석하지 않도록 제공한다.\n\n'
    text+='ProgramGarden 기존 Work10 인터페이스는 보존했다. Work12의 sklearn/boosting/TCN joblib와 새 피처 스키마는 별도 Python 연구 프로세스가 필요하며 CodeNode에 그대로 넣어 실행된다고 주장하지 않는다. 배포 전 별도 버전 포트/아티팩트 pin/상태·리스크 정책 검토가 필요하다. 실제 계좌/주문/유료 배포는0이다.\n\n'
    text+='models/final_refit이 존재하면 전체 가용 성숙 라벨로 다시 fit한 별도 소프트웨어 산출물이다. 위 WFO 성능을 이 새 아티팩트의 미노출 성능이라고 이전하지 않는다. 승인 모델/전략0·외부 주문false·공식23/25 및Stage/Axis는 유지한다.\n'
    (out/'REPORT_KO.md').write_text(text)
    md='# Work12 실제 데이터 인벤토리\n\n'+f"완료1분 입력 {manifest['minute']['rows_valid']:,}, 일봉 {manifest['daily']['rows']:,}. 시간대 ET→UTC, 중복/공백/일봉 오류/수집 coverage는 data_manifest.json 참조.\n\n"
    md+='| Axis/Stage | 실제 재사용 | 한계 |\n|---|---|---|\n| S0/S1 | NQ CSV/UTC/완료5·15분봉/공백·롤 차단 | 계약·공급자 START 명세 미인증 |\n| S2 | 원본 기술 후보·가격 특징·ML·CFA 코드/새 causal 피처 | 수익성 승인 아님 |\n| S3 | 실제 역사 Telegram2채널·Gold 변환 계약 | 실수신 timestamp/collector uptime 없음 |\n| S4 | 기존 ATR/확인·1계약/리스크 비교, 새순차엔진 | 원본 Work10 및 Forward 불변 |\n| S5 | 실제 학습·WFO·비용·재현 | 기노출 후향평가, 신규 독립 Forward 아님 |\n| S6 | Work10 SDK/이관 규격 기준 | 새 joblib 포트/호스팅 미실증 |\n\n'
    md+='## 파일 해시\n\n| 파일 | bytes | SHA256 |\n|---|---:|---|\n'
    md+='\n'.join(f"| {r['path']} | {r['bytes']} | `{r['sha256']}` |"for r in manifest['files'])+'\n\n## 제외·미확보\n\n'
    md+='\n'.join(f"- {r['data']}: {r['reason']}"for r in manifest['excluded'])+'\n'
    (out/'DATA_MANIFEST.md').write_text(md)
    dump(out/'summary.json',summary)
    return summary
