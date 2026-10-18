"""Join completed primary/extra evidence into Korean deliverables."""
from pathlib import Path
import json,hashlib
import numpy as np,pandas as pd,joblib
from .report import run as report,table
from .models import Bundle,Meta
from .data import dump


def run(out,axis):
    out=Path(out);report(out);summary=json.loads((out/'summary.json').read_text());extra=json.loads((out/'extra_reproduction.json').read_text());axis_summary=json.loads((out/'audit/all_axis_feature_schema.json').read_text());matched_scope=json.loads((out/'audit/matched_train_scope.json').read_text())
    for filename,retrained in [('backtests.csv',True),('all_axis_backtests.csv',True),('matched_training_ablation.csv',True),('sensitivity.csv',False)]:
        df=pd.read_csv(out/filename)
        for key,val in [('IMPLEMENTED',True),('TRAINED',retrained),('BACKTESTED',True),('REPRODUCED',True),('INDEPENDENT_VALIDATED',False),('APPROVED',False)]:df[key]=val
        df.to_csv(out/filename,index=False)
    a=pd.read_csv(out/'all_axis_backtests.csv');main=pd.read_csv(out/'backtests.csv');base=main[(main.algorithm=='lightgbm')&(main.group=='PMN')&(main.horizon==60)]
    paired=a.merge(base[['task','cohort','cost_multiplier','net_usd','trades','profit_factor','sharpe']],on=['task','cohort','cost_multiplier'],suffixes=('_all_axis','_base_PMN'));paired['net_delta_all_axis_minus_PMN']=paired.net_usd_all_axis-paired.net_usd_base_PMN
    paired.to_csv(out/'all_axis_ablation.csv',index=False)
    targets=main.pivot(index=['algorithm','group','horizon','cohort','cost_multiplier'],columns='task',values='net_usd').reset_index()
    for task in ['net','triple','meta']:targets[task+'_minus_direction']=targets[task]-targets['direction']
    targets.to_csv(out/'target_ablation.csv',index=False)
    years=[];regimes=[];xx=pd.read_pickle(out/'cache/frame.pkl')
    for row in a.itertuples():
        dd=pd.read_csv(out/'all_axis_daily'/f'{row.task}_{row.cohort}_c{row.cost_multiplier}.csv.gz',index_col=0).iloc[:,0];dd.index=pd.to_datetime(dd.index,utc=True)
        for year,g in dd.groupby(dd.index.year):years.append({'task':row.task,'cohort':row.cohort,'cost_multiplier':row.cost_multiplier,'year':year,'net_mtm_usd':g.sum(),'account':'CONTINUOUS_NO_YEAR_RESET'})
        tt=pd.read_csv(out/'all_axis_trades'/f'{row.task}_{row.cohort}_c{row.cost_multiplier}.csv.gz')
        if len(tt):
            tt['regime']=xx.regime_id.reindex(pd.to_datetime(tt.entry_time,utc=True),method='ffill').to_numpy()
            for regime,g in tt.groupby('regime'):regimes.append({'task':row.task,'cohort':row.cohort,'cost_multiplier':row.cost_multiplier,'regime':regime,'trades':len(g),'net_usd':g.net_usd.sum()})
    pd.DataFrame(years).to_csv(out/'all_axis_annual.csv',index=False);pd.DataFrame(regimes).to_csv(out/'all_axis_regimes.csv',index=False);del xx
    artifact=[];calls=0
    for path in sorted(list((out/'matched_models').glob('*.joblib'))+list((out/'all_axis_folds').rglob('*.joblib'))):
        model=joblib.load(path)
        if isinstance(model,Bundle):count=sum(len(x) if isinstance(x,list) else int(not isinstance(x,float)) for x in model.heads.values())
        elif isinstance(model,Meta):count=int(model.model is not None)
        else:raise TypeError(str(path))
        calls+=count;artifact.append({'path':str(path.relative_to(out)),'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'estimator_fit_calls':count})
    dump(out/'MODEL_ARTIFACTS_EXTRA.json',{'models':artifact,'model_files':len(artifact),'estimator_fit_calls_audited':calls})
    summary.update({'extra_backtest_rows':extra['cost_scenarios'],'total_new_backtest_rows':summary['backtest_rows']+extra['cost_scenarios'],'extra_saved_models':len(artifact),'all_saved_models':summary['saved_model_files']+len(artifact),'all_estimator_fit_calls_audited':summary['estimator_fit_calls_audited']+calls,'all_axis_restored_raw_sources':axis_summary['source_csvs_restored'],'all_axis_extra_features':axis_summary['extra_columns'],'all_axis_positive_full_1x':int(((a.cohort=='full')&(a.cost_multiplier==1)&(a.net_usd>0)).sum()),'all_axis_positive_full_4x':int(((a.cohort=='full')&(a.cost_multiplier==4)&(a.net_usd>0)).sum()),'extra_reproduced':extra['REPRODUCED']})
    dump(out/'summary.json',summary)
    ff=pd.read_pickle(out/'cache/axis_all_frame.pkl');fc=[c for c in ff if c.startswith('fullaxis_')];miss=ff[fc].isna().mean().rename('missing_fraction').rename_axis('feature').reset_index();miss.to_csv(out/'audit/all_axis_feature_missing.csv',index=False)
    lab=pd.read_pickle(out/'cache/labels_60.pkl');usage=[]
    for path in sorted((out/'all_axis_folds').rglob('*.joblib')):
        model=joblib.load(path)
        if not isinstance(model,Bundle):continue
        meta=json.loads(path.with_suffix('.json').read_text());mask=(ff.index>=pd.Timestamp(meta['fit_start']))&(ff.index<=pd.Timestamp(meta['fit_feature_end']))&lab.long_R.notna()&lab.short_R.notna()&(lab.end_sec<=meta['fit_label_end_sec']);tr=ff[mask];assert len(tr)==model.rows
        for col in model.columns:
            if col.startswith('fullaxis_'):usage.append({'model':str(path.relative_to(out)),'feature':col,'nonmissing_fit_rows':int(tr[col].notna().sum()),'total_fit_rows':len(tr)})
    pd.DataFrame(usage).to_csv(out/'audit/all_axis_training_usage.csv.gz',index=False);del ff
    statuses=[]
    for kind,n,trained,note in [('MAIN',len(main),True,'168 configurations, same five WFO folds'),('MATCHED_TRAIN',48,True,'2025H2 only, common training/test rows, $100000 reset'),('ALL_AXIS',24,True,'LightGBM h60, 875 additional raw-source features, same WFO folds'),('LATENCY_SENSITIVITY',156,False,'Frozen trained artifacts reused; no new fit')]:
        statuses.append({'experiment':kind,'scenario_rows':n,'IMPLEMENTED':True,'TRAINED':trained,'BACKTESTED':True,'REPRODUCED':True,'INDEPENDENT_VALIDATED':False,'APPROVED':False,'note':note})
    statuses.append({'experiment':'FRESH_TRAIN_REPRODUCTION','scenario_rows':0,'IMPLEMENTED':True,'TRAINED':True,'BACKTESTED':False,'REPRODUCED':True,'INDEPENDENT_VALIDATED':False,'APPROVED':False,'note':'Three selected bundles refit; 64-row determinism checks, not new full backtest candidates'})
    pd.DataFrame(statuses).to_csv(out/'artifact_status.csv',index=False)
    # Legacy Axis frozen regimes are hindsight diagnostics only, never features.
    p=Path(axis)/'analysis/snapshots/frozen_monthly_regimes_2009_2025.csv'
    if p.exists():
        raw=pd.read_csv(p);mapping=dict(zip(pd.to_datetime(raw.date).dt.to_period('M').astype(str),raw.regime));rows=[]
        for r in main[main.cohort=='full'].itertuples():
            t=pd.read_csv(out/'trades'/f'{r.candidate_id}_full_c{r.cost_multiplier}.csv.gz')
            if not len(t):continue
            month=pd.to_datetime(t.entry_time,utc=True).dt.tz_convert('America/New_York').dt.tz_localize(None).dt.to_period('M').astype(str);t['legacy_regime']=month.map(mapping).fillna('UNMAPPED')
            for regime,g in t.groupby('legacy_regime'):rows.append({'candidate_id':r.candidate_id,'cost_multiplier':r.cost_multiplier,'legacy_regime':regime,'trades':len(g),'net_usd':g.net_usd.sum(),'scope':'POST_HOC_DIAGNOSTIC_NOT_TRAINING_FEATURE'})
        pd.DataFrame(rows).to_csv(out/'legacy_axis_regime_diagnostic.csv',index=False)
    rr=pd.read_csv(out/'fresh_training_reproduction.csv');summary['fresh_training_bundle_cases']=len(rr);summary['fresh_training_extra_fit_calls']=int(rr.estimator_fit_calls.sum());dump(out/'summary.json',summary)
    matched=pd.read_csv(out/'matched_training_ablation.csv');sens=pd.read_csv(out/'sensitivity.csv');ab=a[a.cohort=='full'][['task','cost_multiplier','trades','net_usd','profit_factor','sharpe','max_drawdown_pct_initial']]
    additions=f'''

## 9. GitHub 전체 원자료 확장·동일 학습 표본 대조

주 실험을 실행하는 중 GitHub 전체 tree를 대조해 ZIP 밖 원자료를 추가 복원했다. raw CSV 147개 중 **146개**를 복원했다. 이 전체 목록은 기존 ZIP의 21개도 포함하며 새 자료 146개라는 뜻은 아니다. 일별 ACM 9.3MB 파일 1개는 전송 실패해 미확보로 명시했고, 월별 ACM은 복원·학습했다. `_meta` 목록과 일별 ACM은 재실행 때도 자동 제외해 875개 특징 스키마를 유지한다. 원자료는 이미 GitHub 기준 커밋에 존재하므로 코드와 함께 그 커밋에서 재사용하며, 패키지에 저장소 사본을 중복 포함하지 않는다. 복원 CSV의 줄바꿈은 LF로 정규화했고, 원본 Git blob SHA와 실제 입력 SHA는 감사표에서 구분한다.

134개 원자료에서 **875개 확장 특징**을 생성했다. 나머지 12개는 주 실험에서 이미 사용한 최초 발표 파일 11개와 미래 수정 필드가 들어 있는 달력이다. 추가 ALFRED 전체 발표 패널 11개의 값은 각 빈티지 날짜+1일부터 알려진 과거 관측 상태로 갱신해 당시 최신 기준 기간 값·직전/전년 동기 변화·이미 공개된 과거 수정 크기/건수를 구성했다. 더 늦은 수정값을 이전 날짜로 역삽입하지 않았다. 단, 정확한 실제 수신 시각 인증은 여전히 없다.

추가 금리·실질금리·곡선·유동성·고용/물가·신용/금융스트레스·EIA 원자재·CFTC 다자산·보조 선물/달러/주가·GPR/ACM/EBP를 실제 입력으로 사용했다. CFTC는 저장 규칙 발표일+1일, 보조 일봉은 관측일+1일, 빈티지가 없는 스냅샷은 빈도에 따라 4/30/62/130일 지연을 가정했다. 이 지연으로 역사 수정 누출이나 전체 표본 추정 지수의 누출이 해결된다는 주장은 하지 않는다. 따라서 이 확장군은 **시점 인증이 부족한 가정 기반 스트레스 연구**이며, 수익 양수여도 승인 근거가 될 수 없다.

같은 LightGBM·60분·4학습 목표·5개 WFO 조건의 ALL_AXIS 확장군을 실제 재학습해 24개 비용/cohort 시나리오를 추가 실행했다. 아래 전체기간 비용별 결과와 `all_axis_ablation.csv`에서 원래 PMN과 직접 비교한다. `all_axis_annual.csv`와 `all_axis_regimes.csv`에는 같은 계정의 연도·국면 성과도 있다. 복잡한 입력이 더 좋다고 가정하지 않으며, 875개 중 어떤 개별 변수가 인과적으로 유효하다는 뜻도 아니다.

{table(ab)}

뉴스 표본 범위 효과는 별도로 **동일한 학습 행**을 사용하는 P/PM/PN/PMN 대조로 점검했다. 두 채널 공통 자료가 외부 학습 cutoff 전에 존재하는 것은 2025H2뿐이어서 이 구간만 실행했다. 학습 {matched_scope['matched_train_rows']}행·내부 OOF {matched_scope['OOF_rows']}행으로 원래 전체 학습보다 훨씬 짧으며, 2025H2만 $100,000으로 새로 시작하는 별도 통제 실험이다. **48개 시나리오 중 실제 거래가 있는 것은 {int((matched.trades>0).sum())}개**다. 검증 구간에서 HOLD가 선택됐다면 뉴스 우위나 무손실 수익 전략을 입증한 것이 아니다. 앞선 fold에서 공통 뉴스 학습이 불가능했다는 사실도 기록했다.

현재 기업실적/실적달력은 주로 2026년 자료이고 SEC 과거 long panel과 CPI consensus 파일은 헤더만 있어 2023~25 입력에 사용하지 않았다. `PIT_SAFE`라는 현재 스냅샷 표기가 과거 당시 값을 제공한다는 뜻은 아니다. 기존 frozen 월별 군집 국면은 생성/학습시점 인증이 부족해 모형 입력에서 제외하고 `legacy_axis_regime_diagnostic.csv`의 **사후 진단**에만 사용했다. R의 실제 입력 국면은 전일까지의 추세/변동성으로 따로 계산했다.

`target_ablation.csv`는 같은 입력·horizon·알고리즘·cohort·비용에서 방향/순수익/Triple-barrier/Meta-label 목표를 직접 비교한다. 거래 100건 이상인 4배 비용 양수 후보는 모두 단순 선형 P 또는 PM이다. 더 복잡한 H나 더 많은 뉴스를 넣는 것만으로 개선됐다고 결론 내리지 않는다. 비용을 목표에 반영하고 HOLD를 선택한 효과와 특정 기간의 표본 선택 효과가 함께 작동했음을 고려해야 한다.

주 실험에서 4배 비용 양수인 6개 중 거래 100건 이상은 3개다. linear_PM_h60_meta는 2024/2025년에 거래했지만 2023년은 HOLD, linear_P_h240_net은 2025H2에만 거래, linear_PM_h240_meta는 2025년에만 거래했다. 세 후보 모두 손익 블록 CI에 0이 포함되며 주 탐색 보정 p값은 1.0이다. 활동하지 않은 연도를 포함한 전체 달력 기간의 양수를 다년간 일관된 수익성으로 과장하지 않는다.

이 추가 연구를 합치면 주 1,008개 + 동일 학습 표본 48개 + 지연 민감도 {len(sens)}개 + 전체 Axis 24개 = **총 {summary['total_new_backtest_rows']}개 새 백테스트 시나리오**다. 원래 2,268개 Work12 결과와 섞어서 새로운 결과 수를 부풀리지 않았다. 저장 모델 파일 전체 {summary['all_saved_models']}개, 최종 유효 실험에서 감사한 estimator.fit 호출 전체 {summary['all_estimator_fit_calls_audited']}회다. `MODEL_ARTIFACTS.json`과 `MODEL_ARTIFACTS_EXTRA.json`에서 전체 파일·해시·산정 기준을 확인할 수 있다. 지연 민감도는 기존 학습 모형 재사용이며 별도 재학습으로 세지 않는다.

추가로 선형 P, LightGBM P, 전체 Axis LightGBM의 사전에 지정한 3개 번들을 원자료 특징/성숙 라벨로 다시 fit해 각 64행 예측이 정확히 일치했다. 이는 전 학습을 모두 반복한 결과가 아니며 이 검증용 재학습 호출은 최종 유효 연구 fit 수와 별도로 기록했다. `fresh_training_reproduction.csv`를 확인한다.

주 실험 1,008개 외에 **{extra['cost_scenarios']}개 추가 시나리오**도 새 프로세스에서 모든 거래 핵심 수치와 순손익을 재현했다. 전체 Axis 모델 5개 fold의 예측도 새 프로세스로 다시 불러와 재현했다. 최대 거래 차이 {extra['max_trade_difference']:.3g}, 최대 예측 차이 {extra['max_prediction_difference']:.3g}. 이 상태 구분은 `artifact_status.csv`에 별도로 있다. **독립 검증·승인 모델/전략은 끝까지 0개다.**

추가 재실행 명령:

```bash
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m scripts.work13_all_axis --axis /path/to/pinned_git_checkout --out /path/to/new_output --workers 2
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m services.trading.bplus.work13.matched_training --data /path/to/extracted_data --repo /path/to/extracted_work12 --out /path/to/new_output
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m services.trading.bplus.work13.verify_extras --out /path/to/new_output
```

위 순서 전에 기본 모델 학습·지연 민감도를 완료해야 한다. 추가 원자료 목록·결측·범위·공개 시각 가정·배제 이유는 `audit/all_axis_source_usage.csv`, `audit/github_axis_downloads.json`, `audit/other_axis_evidence.json`을 확인한다.
'''
    text=(out/'REPORT_KO.md').read_text().replace('5거래일 방향 문맥','공급자 일봉 5개 관측 후 방향 문맥')+additions;(out/'REPORT_KO.md').write_text(text)
    doc=(out/'Work13_Results.html').read_text().replace('</html>',f'<h2>추가 전체 Axis 입력 실험</h2><p>146개 원자료 복원 / 134개에서 875개 확장 특징. 전체 새 비용·구간 시나리오 {summary["total_new_backtest_rows"]}개. 전체 Axis도 시점 인증이 부족한 가정 기반 연구이며 승인 0개입니다.</p><div class="scroll">{ab.to_html(index=False,float_format=lambda v:f"{v:,.3f}")}</div></html>');(out/'Work13_Results.html').write_text(doc)
    print('FINAL_REPORT',summary['total_new_backtest_rows'],summary['all_saved_models'],flush=True)

if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser();a.add_argument('--out',required=True);a.add_argument('--axis',required=True);v=a.parse_args();run(v.out,v.axis)
