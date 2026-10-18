"""Evidence-driven Korean report and compact, standalone HTML result tables."""
from pathlib import Path
import json,hashlib,html
import numpy as np,pandas as pd,joblib
from .data import dump
from .models import Bundle,Meta

def table(df):
    if df.empty:return '해당 표본 없음.'
    def cell(v):
        if isinstance(v,(float,np.floating)):return f'{v:.4f}' if np.isfinite(v) else 'NA'
        return str(v).replace('|','/')
    return '| '+' | '.join(map(str,df.columns))+' |\n| '+' | '.join(['---']*len(df.columns))+' |\n'+'\n'.join('| '+' | '.join(cell(v) for v in row)+' |' for row in df.itertuples(index=False,name=None))

def run(out):
    out=Path(out);z=pd.read_csv(out/'backtests.csv');s=json.loads((out/'summary.json').read_text());old=json.loads((out/'audit/work12_summary.json').read_text());repro=json.loads((out/'reproduction.json').read_text())
    b=z[(z.cohort=='full')&(z.cost_multiplier==1)].copy();f=z[(z.cohort=='full')&(z.cost_multiplier==4)]
    eligible=b[b.trades>=100].sort_values('net_usd',ascending=False);top=eligible.head(10).copy()
    top['cost4_net_usd']=top.candidate_id.map(f.set_index('candidate_id').net_usd)
    cols=['candidate_id','trades','net_usd','profit_factor','sharpe','sortino','max_drawdown_pct_initial','cost4_net_usd','daily_block_CI_low','daily_block_CI_high']
    top[cols].to_csv(out/'top_exploratory.csv',index=False)
    group=[]
    for g in ['P','PM','PN','PMN','R','H','PMN_core']:
        a=b[b.group==g];q=a[a.trades>=100]
        group.append({'group':g,'configurations':len(a),'positive_1x':int((a.net_usd>0).sum()),'positive_4x':int((f[f.group==g].net_usd>0).sum()),'zero_trades':int((a.trades==0).sum()),'median_trades':float(a.trades.median()),'best_with_100_trades_usd':float(q.net_usd.max()) if len(q) else np.nan})
    gs=pd.DataFrame(group);gs.to_csv(out/'group_summary.csv',index=False)
    representative=z[(z.algorithm=='lightgbm')&(z.horizon==60)&(z.task=='net')][['group','cohort','cost_multiplier','trades','net_usd','profit_factor','sharpe','max_drawdown_pct_initial']]
    representative.to_csv(out/'fixed_h60_net_comparison.csv',index=False)
    cards=json.loads((out/'fit_cards.json').read_text());estimator_calls=0;artifacts=[]
    for p in sorted((out/'models').rglob('*.joblib')):
        model=joblib.load(p);count=0
        if isinstance(model,Bundle):
            for name,m in model.heads.items():
                count+=len(m) if isinstance(m,list) else int(not isinstance(m,float))
            row={'model':str(p.relative_to(out)),'fit_rows':model.rows,'type':'base_bundle','estimator_fit_calls':count,'text_active':bool(getattr(model,'text_active',False)),'text_vocabulary_terms':len(model.tfidf.vocabulary_) if getattr(model,'text_active',False) else 0}
        elif isinstance(model,Meta):count=int(model.model is not None);row={'model':str(p.relative_to(out)),'type':'OOF_meta','estimator_fit_calls':count}
        elif 'hybrid' in model:
            # Saved final OOF stack plus the actual earlier-within-OOF stack
            # used only to generate right-half OOF predictions for H meta.
            count=2;row={'model':str(p.relative_to(out)),'type':'hybrid_stack','estimator_fit_calls':count,'unsaved_secondary_OOF_stack_fit_calls':1}
        else:count=1;row={'model':str(p.relative_to(out)),'type':'daily_outer','estimator_fit_calls':count}
        estimator_calls+=count;row['sha256']=hashlib.sha256(p.read_bytes()).hexdigest();row['bytes']=p.stat().st_size;artifacts.append(row)
    inner_daily=sum(c.get('role')=='DAILY_INNER_OOF' for c in cards);estimator_calls+=inner_daily
    dump(out/'MODEL_ARTIFACTS.json',{'artifacts':artifacts,'saved_model_files':len(artifacts),'actual_estimator_fit_calls_derived_from_artifact_types_and_fit_receipts':estimator_calls,'unsaved_inner_daily_fit_calls':inner_daily,'scope':'FINAL_VALID_EXPERIMENTS_ONLY; aborted development attempts excluded', 'note':'Bundle contains two regression heads (single multioutput linear fit or two LightGBM fits), direction and triple classifiers. Constant fallbacks do not call estimator.fit. Each H artifact includes one saved fit and one secondary chronological OOF fit counted above. This is audited reconstruction, not a wall-clock call profiler.'})
    s['saved_model_files']=len(artifacts);s['estimator_fit_calls_audited']=estimator_calls;s['positive_1x_at_least_100_trades']=int(((b.net_usd>0)&(b.trades>=100)).sum());s['positive_4x_at_least_100_trades']=int(((f.net_usd>0)&(f.trades>=100)).sum());dump(out/'summary.json',s)
    st=pd.DataFrame([{'상태':k,'값':v} for k,v in s['status'].items()])
    macro=pd.read_csv(out/'audit/macro_availability.csv');m=json.loads((out/'audit/minute.json').read_text());d=json.loads((out/'audit/daily.json').read_text())
    mf=pd.read_csv(out/'forecast_metrics.csv');selection=json.loads((out/'selection.json').read_text())
    sensitivity=pd.read_csv(out/'sensitivity.csv') if (out/'sensitivity.csv').exists() else pd.DataFrame()
    audittext=f'''# Work13 — CME MNQ 전체 데이터 통합 AI 재학습·백테스트

**승인 전략 0개. IMPLEMENTED·TRAINED·BACKTESTED·REPRODUCED는 완료했으며, INDEPENDENT_VALIDATED·APPROVED는 false다.**

전체 기간 기본 비용 양수는 {s['full_positive_1x']}/{s['candidate_count']}개, 4배 비용 양수는 {s['full_positive_4x']}개다. 기본 비용에서 거래 100건 이상인 양수 후보는 {s['positive_1x_at_least_100_trades']}개다. 이는 기노출 자료에서 수행한 후향 탐색 결과이며 독립적으로 확인된 수익성이나 실제 MNQ 체결 실적을 뜻하지 않는다. 거래 0건인 구성 {s['no_trades_at_base']}개는 수익 전략으로 세지 않는다.

## 1. 인계 검증과 보호

요청문 SHA `fcb4ae7244ab25d6eb002ad0fcffa12a0e916f87`에는 한 글자 오기가 있었다. GitHub의 지정 Work12 브랜치 최종 커밋은 **`fcb4ae7244ab25d6eb002ad05cffa12a0e916f87`**이다. 실제 최종 커밋은 ZIP의 소스 커밋 `ab33a4296b871b6f0e9fc8d3eee4a9d75be76439`의 자식이며, 복원한 data/models/pipeline/backtest.py Git blob 해시가 실제 GitHub 파일과 일치한다. 이 최종 커밋에서 `work13-integrated-multimodal-research-20261018` 브랜치를 생성했다.

원본 9개 모델군과 585회 학습·72회 최종 재학습 아티팩트, 756개 전략·2,268개 비용 결과·거래 원장·저장 신호·예측을 복원했다. 기존 전체 756개 원장은 다시 읽어 회계 항등식을 확인했다. 원본 학습 585회를 불필요하게 다시 실행했다고 주장하지 않는다. 새 연구는 기존 9개 계열을 모두 감사한 뒤 정규화 선형 모델과 LightGBM 2개 계열의 목표·결합 구조를 다시 학습했다. 원본 최종 재학습 72개는 기존 미승인 아티팩트로 보존하며 새 검증 성과를 이전하지 않는다.

Work9/10, Draft PR #4, 동결 Forward 원장, Work11/12 파일은 수정·삭제하지 않았다. 이전 환경의 미커밋 변경은 볼 수 없어 완료로 가정하지 않았다. 실제 주문·운영 승격·유료 배포 0건. 10월 19일 예정 DEMO Forward 관측은 이 연구와 분리돼 있다.

## 2. 데이터 보유·사용·가용 시각

|자료|복원·사용|검증 한계|
|---|---|---|
|NQ 1분봉|{m['rows_valid']:,}행, 2022-12-26~2025-12-11 ET, 5/15분 완성 봉과 전일 관측 가격·1분 체결 경로에 사용|정확히 Excel 최대 데이터 행 수라 원본 절단 가능성을 배제하지 못한다. 시작/끝 밖 가격을 복원했다고 주장하지 않는다.|
|공급자 일봉|{d['rows']:,}행, 1999-06-22~2026-10-16; 상대수익·변동성·추세와 purged 5일 일봉 전문가에 사용|중복 {d['duplicates_removed']:,}개·OHLC 오류 {d['invalid_rows']}개 제거. 각 WFO cutoff 전에 성숙한 행만 학습; 2026년 일봉은 2023~25 평가에 역삽입하지 않는다.|
|Telegram|74,702건 모두 읽어 과거 60분 수치 요약에 기여 가능한 자료로 정렬. 관측 문서의 최근 1건 TF-IDF(최대 192 unigram/bigram) 사용|모든 기사 본문이 감독학습에 들어갔다는 뜻이 아니다. 가격·학습 시점과 겹치는 기사 및 최근 문서만 사용. 사전학습 FinBERT/임베딩 모델은 사용하지 않았다.|
|ALFRED|CPI·Core CPI·GDP·실업수당·산업생산·고용·PCE·Core PCE·PPI·소매판매·실업률 11개 최초 발표 파일|빈티지 날짜+1일 가정. 정확한 시·분 공개 시각과 실수신 증빙·모든 수정 빈티지는 없다. 동일 빈티지 날짜는 가장 최근 기준 기간을 선택한다.|
|금리·VIX·달러·기대인플레이션·신용·VXN·WALCL|최신 스냅샷 9개, 관측일+4일 가정의 확장 실험에 실제 사용|지연을 줘도 수정 이력 누출이 없어지는 것은 아니다. **PIT 인증 자료가 아니다.** VXN/WALCL의 저장 빈티지는 2026-10-01이므로 최초 발표 자료로 취급하지 않는다.|
|CFTC NQ TFF|레버리지펀드 순포지션/OI, 저장된 규칙 발표일+1일 가정|휴일·정부 셧다운 등 실제 지연과 수정본 이력을 검증하지 못했다. PMN_core에도 포함되므로 strict PIT라고 부르지 않는다.|
|2026년 10월 채팅·사진|파일 목록을 감사하되 감독학습 제외|2022~25 분봉과 가격 중첩 없음. 과거 뉴스로 역삽입하지 않았다.|

`audit/macro_availability.csv`는 원자료 21개별 사용 행·결측·빈티지 범위와 공개 시각 가정을 기록한다. 금리·변동성 등 최신 스냅샷을 포함하는 PM/PMN/R/H와 ALFRED+CFTC만 사용하는 PMN_core를 함께 제공한다. **가용 시각이 인증된 완전한 멀티모달 연구를 완료했다는 주장은 하지 않는다.**

분봉 세그먼트 {m['minute_segments']}개, 기존 휴장 판별 휴리스틱상 예상 밖 공백 시작 {m['unexpected_gap_starts']}개다. 보간으로 관측을 만들지 않았다. 공급자 일봉과 분봉 일말 종가의 기존 754일 비교 중앙 차이는 약 1,513.01pt였다. 정확한 연속선물 보정·계약·세션 경계를 확보하지 못했으므로 동일한 가격 수준으로 간주할 수 없다. Work13 주문 위험은 분봉에서 계산한 ATR만 사용하며 공급자 절대 일봉 ATR로 분봉 손절 폭을 정하지 않는다. 공급자 상대 특징도 출처 불확실성이 남는다. NQ와 MNQ의 호가·유동성 차이와 실제 만기별 롤 비용은 이 자료로 검증할 수 없다.

뉴스 게시+5분을 기본 가용 시각으로 가정한다. WalterBloomberg 2023년은 1건, FinancialJuice는 2025-03-05부터다. 직전 24시간 채널 활동은 수집기 uptime을 증명하지 않는다. 미관측 기간의 뉴스 수치는 결측으로 처리하며, 주제 없는 0건과 구별한다. TF-IDF는 각 학습 구간에서만 fit하고 뉴스 자료가 없는 학습 구간에는 가짜 문서를 학습하지 않는다. 수정·삭제 이력과 실수신 지연은 미확보다. 두 채널 공통 관측 구간 비교도 사후 아카이브 선택 효과를 완전히 제거하지 못한다.

## 3. Work12 손실 원인

756개 모두 기본 비용 손실이라는 결론을 원장에서 재확인했다. 총가격 손익이 양수인 전략은 {old['gross_positive_strategies']}개, 공백 페널티 후·거래비용 전 양수는 {old['pre_cost_after_gap_positive']}개였다. 따라서 비용만의 문제와 원래 가격 경로에서 음수인 전략을 구분해야 한다. {old['hard_lock_strategies']}개는 hard-loss 출구를 기록했고, 이후 거래 0인 연도를 안정성으로 해석하면 안 된다.

기존 최상위 탐색 후보 xgboost_A30_D_e15_s2: 2,344거래, 총가격 이익 $6,491 − 공백 페널티 $489 − 거래비용 $9,376 = **−$3,374**. 거래당 총가격 이익 $2.77은 왕복 비용 $4보다 작았다. 방향 예측 평균 AUC는 A 약 0.5046, B 약 0.5070이다. C의 평균 AUC 약 0.5307도 서로 다른 학습 목표와 실행 경로를 잇는 지표이며, A/B 모두보다 높은 실제 순손익을 보장하지 않았다. 기존 C 개선 비교 0/216이라는 결과도 보존한다.

`audit/work12_loss_decomposition.csv`는 756개별 총손익·공백 페널티·비용을, `work12_exits.csv`는 STOP/TARGET/TIME/공백/롤/세션/계정 제한별 기여를, `work12_segments.csv`는 LONG/SHORT·연도·시간별 결과를 기록한다. `work12_regimes.csv`의 기존 국면별 성과도 보존했다. 서로 겹치는 전략의 손익을 합쳐 하나의 포트폴리오 수익으로 제시하지 않는다.

## 4. 구현한 구조와 실제 학습

|실험군|입력·구조|
|---|---|
|P|완성 5/15분 가격·실제 1분 특징·과거 공급자 상대 일봉·분봉 출처 전일 관측 문맥|
|PM|P + 최초 발표 11개·CFTC·최신 시장/거시 스냅샷 확장|
|PN|P + 뉴스 수치/가용성 + 학습 구간 TF-IDF|
|PMN|P + 매크로 + 뉴스|
|R|PMN의 전일 추세/변동성 4국면 전문가. 과거 표본 부족 시 글로벌 PMN 폴백|
|H|P·PMN·R의 진짜 OOF 예측 + purged 장기 일봉 전문가. 동일 실행 horizon의 두 순수익/R 헤드를 학습|
|PMN_core|PMN에서 최신 스냅샷 9개를 제외한 대조군|

새 구조는 ① 방향 분류, ② 실제 barrier 경로의 LONG/SHORT 순수익/R 회귀, ③ LONG/SHORT/HOLD triple-barrier 분류, ④ OOF 기반 방향 거래의 비용 후 양수 여부 meta-label을 학습한다. 순수익/R은 1.5 ATR stop·3 ATR target·1분 OHLC·공백 페널티·왕복 2pt를 반영하고 [-10,10]으로 학습 꼬리를 제한한다. 개인 거래 라벨에는 포트폴리오 누적 손실 한도를 넣을 수 없으므로, 계정·세션 제한은 최종 순차 실행에서 적용한다. 방향 모형 자체가 비용 최적화됐다고 부르지 않는다.

P/PM/PN/PMN도 단순 뉴스 가중치 변경에 그치지 않고 각 입력으로 다시 fit했다. R 전문가 역시 국면 표본에 재학습했고 H는 단순 투표 대신 OOF 순수익/R 회귀와 OOF 오차 기반 결합을 학습한다. H meta-label에는 OOF 안에서 다시 시간 순서를 나눈 예측을 사용해 같은 라벨로 fit한 결합 예측을 OOF라고 부르지 않았다. 일봉 전문가는 5거래일 방향 문맥이며 별도 20일 스윙 거래 전략을 새로 검증했다는 뜻은 아니다.

저장 모델 파일 **{len(artifacts)}개**, 학습 receipt **{len(cards)}개**, 아티팩트 종류와 저장되지 않은 내부 OOF fit을 감사해 산출한 estimator.fit 호출 **{estimator_calls}회**다. 이는 최종 유효 실험의 아티팩트/receipt 기반 재구성 횟수이며 초기 개발 실패·중단 시도는 제외했다. 런타임 전체 호출을 계측한 profiler 수치는 아니다. 기존 Work12의 585회와 별개이며, 멀티헤드 번들과 개별 estimator.fit 횟수를 혼동하지 않는다. `MODEL_ARTIFACTS.json`에 산정 기준을 남겼다.

## 5. Purged WFO·OOF·순차 체결

2023H2/2024H1/2024H2/2025H1/2025H2의 5개 expanding WFO를 사용한다. 각 테스트 직전 90일은 게이트 선택 검증이며, 기본 모델 학습 라벨은 그 검증 시작 전에 성숙해야 한다. 내부 OOF는 외부 학습 기간의 약 55% 시점 이전으로 기본 모델을 제한하고 이후 구간의 성숙한 예측으로 meta/하이브리드를 학습한다. 30/60/240분 고정 horizon+1분 또는 그보다 늦은 실제 공백 청산 시각으로 보수적으로 purge했다. 검증 자료를 학습에 재사용해 테스트 직전 재학습하지 않는다.

매 15분의 준비된 의사결정 행을 모두 사용하고, 기존 20,000행 균등 thinning은 제거했다. 모든 1분 관측은 가격 특징 및 체결 경로의 원자료다. imputer/scaler/TF-IDF는 각 fit 구간에서만 학습했다. 매 후보·fold에서 사전 선언한 게이트 3개를 검증 구간 순차 백테스트로 비교해 순손익 − 0.25×MDD를 최대화하며, 모두 0 이하이면 HOLD를 고른다. 테스트 결과로 게이트를 바꾸지 않았다. 총 {len(selection)}개의 fold별 선택 중 HOLD 선택은 {sum(i['all_hold_selected'] for i in selection)}개다.

완성 5분봉+1초 신호는 아직 시작하지 않은 다음 관측 1분봉 시가로 진입한다. stop-first, 0.25pt tick 반올림, 1계약, $1,000 단일 위험/세션 제한·$10,000 hard loss, 기존 넓은 분기 롤 창 차단을 사용했다. 알 수 없는 공백은 다음 실제 open과 별도 보수적 penalty로 처리한다. 공백이 생길 미래를 보고 진입을 없애지 않는다. 연속 계정으로 fold를 연결하고 검증·테스트 경계에서 계정을 초기화하지 않는다. 이는 연속 NQ를 MNQ $2/pt로 환산한 연구용 체결 대용치다.

PF는 비용 후 거래 이익/손실, Sharpe는 거래 세션 수익률(첫 세션 포함) 기준, Sortino는 하방 2차 부분모멘트 기준이다. MDD는 초기 $100,000 대비 달러 drawdown이며, 분봉 내부 보수적 adverse drawdown은 별도 열이다. 원본 Work12의 달력일·음수 수익 표준편차 방식과 달라 Sharpe/Sortino 숫자만 직접 순위 비교하지 않는다. 원장 달러 손익은 같은 엔진으로 비교할 수 있다.

## 6. 전체기간·공통뉴스기간 결과

기본 144개 + core 대조 24개 = **168개 구성**, 2개 cohort × 비용 1/2/4배 = **1,008개 주 백테스트**다. 모든 비용별 거래 원장을 저장했다. 두 채널 공통 과거 활동 마스크는 모든 실험군에 동일하게 적용한다. 전체 기간 주계정과 뉴스 관측 구간 제한 실험은 별개다.

{table(gs)}

아래는 거래 100건 이상·기본 비용 순손익 순위다. **테스트를 본 탐색용 정렬**이며 검증된 승자나 승인 목록이 아니다. 같은 후보의 4배 비용도 함께 표시한다.

{table(top[cols])}

`fixed_h60_net_comparison.csv`는 사전 고정한 LightGBM·60분·순수익 회귀 구성의 전체/공통 구간·비용별 결과로, 사후 최고 후보 선택 효과를 줄여 비교할 수 있다. `ablation.csv`는 같은 알고리즘·horizon·목표·cohort·비용에서 PM−P, PN−P, PMN−PM/PN, R−PMN, H−PMN, PMN−core 차이를 기록한다. 총손실 감소만으로 뉴스나 복잡한 구조가 우수하다고 단정하지 않는다. 거래 수·평균 거래 손익·노출·양수 기대손익을 함께 보아야 한다.

이 연구는 Work12 결과를 이미 본 후의 후속 탐색이고 공식 사전등록 실험이 아니다. 2025년은 반복 열람한 자료이므로 독립 홀드아웃이 아니다. `annual.csv`는 계정 연속성을 유지한 연도별 MTM 손익이고 `regimes.csv`는 진입 당시 알려진 국면별 거래 성과다. 2023/2025는 부분 기간이며, 계정 hard lock 이후 거래가 없는 해를 모델 안정성으로 해석하지 않는다.

일별 5세션 원형 블록 부트스트랩 600회 CI와 주 실험 336개 후보/cohort 비교에 대한 Bonferroni 단측 Sharpe 근사를 제공했다. 이는 정확한 DSR도 아니고 Work11/12 전체 탐색 이력까지 보정한 전역 p-value도 아니다. CI·수익 양수만으로 승인하지 않는다.

## 7. 가용 시각 민감도와 재현

LightGBM h60의 모델·검증 게이트를 고정한 채 뉴스 게시 지연을 기본 5분에서 0/15/30분으로 바꿨고, macro는 기본 가정에 7일을 더했다. 0분은 낙관적 경계다. 바뀐 시각으로 검증 게이트를 다시 고르지 않았다. `sensitivity.csv`와 모든 별도 거래 원장을 제공한다. 이것은 새로운 독립 검증이 아니다.

새 프로세스에서 모델을 다시 불러온 **{repro['prediction_cases']}개 모델군/fold/horizon 묶음의 각 64행**과 **{repro['backtest_cases']}개 전체 주 백테스트**를 재실행했다. 예측 최대 차이 {repro['prediction_max_abs_difference']:.3g}, 거래 주요 수치 최대 차이 {repro['backtest_max_abs_difference']:.3g}. 모든 purged label-end 검사를 통과했다. 원본 Work12 저장 신호 2개도 별도 재생해 `audit/work12_signal_reproduction.json`에 결과를 남겼다. 재현은 같은 코드·자료의 반복 실행 일치이며 독립적인 경제 검증과 다르다.

{table(st)}

실제 MNQ 계약별 가격·호가, 검증된 롤 체인, 공개/수신 시각·수정 이력, 미노출 Forward 관측이 부족하므로 **승인 전략은 0개**다. 연구 모형이나 이 결과를 Work10/DEMO Forward 운영 모델로 승격하지 않았다.

## 8. 산출물과 재실행

- `backtests.csv`: 전체 1,008개 요약. `trades/`: 비용·cohort별 모든 주 거래 원장. `daily/`: 같은 계정의 세션별 MTM 손익.
- `models/`, `MODEL_ARTIFACTS.json`: 실제 학습 아티팩트·해시·fit 산정. 최종 WFO 모델도 승인된 운영 모형은 아니다.
- `folds/`, `selection.json`, `forecast_metrics.csv`: fold별 예측·purge 증거·OOF·검증 선택. `signals/`: 동결 테스트 신호.
- `ablation.csv`, `annual.csv`, `regimes.csv`, `sensitivity.csv`, `sensitivity_trades/`: 입력·목표·시점·연도·국면 대조.
- `audit/`: 원자료·시점·공백·결측·Work12 손실 분해·GitHub 기준 검증. `prediction_reproduction.csv`, `backtest_reproduction.csv`, `reproduction.json`, `tests.log`, `train_*.log`, `run.log`: 재현·실행 증거.
- 코드·테스트·requirements: GitHub의 Work13 브랜치와 SOURCE_COMMIT.json에 고정한 커밋으로 전달한다. GitHub에 이미 있는 raw 자료도 같은 커밋에서 재사용한다. 원본 분봉·일봉·뉴스는 제공받은 Work12 데이터 ZIP을 사용한다. 실제 실수신/계약 자료를 새로 확보했다고 주장하지 않는다.

```bash
python -m pip install -r requirements-work13.txt
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m scripts.work13_parallel --data /path/to/extracted_data --repo /path/to/extracted_work12 --out /path/to/new_output --workers 3
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m services.trading.bplus.work13.verify --data /path/to/extracted_data --repo /path/to/extracted_work12 --out /path/to/new_output
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m services.trading.bplus.work13.sensitivity --data /path/to/extracted_data --repo /path/to/extracted_work12 --out /path/to/new_output
```

데이터 ZIP의 뉴스 하위 ZIP을 `news/history/`에 먼저 풀어야 한다. `--repo`는 Work12 학습 ZIP을 푼 위치로 지정해 `data/raw` 21개와 원본 저장 신호를 찾는다. 고정한 GitHub 커밋의 저장소 루트에서 실행한다. 패키지에 실행 캐시가 없어도 원자료에서 재생성한다. 기본 학습 경로는 완료 fold를 재사용하므로 **처음부터 재학습하려면 새 출력 디렉터리를 사용**한다. joblib은 이 연구에서 직접 생성한 신뢰된 파일만 읽는다.
'''
    (out/'REPORT_KO.md').write_text(audittext)
    css='body{font-family:system-ui,sans-serif;background:#f5f7fb;color:#16253c;max-width:1200px;margin:30px auto;padding:0 24px}h1{font-size:32px}h2{margin-top:36px}table{border-collapse:collapse;background:white;width:100%;font-size:13px}th,td{padding:9px;border-bottom:1px solid #dce2ec;text-align:right}th:first-child,td:first-child{text-align:left}.status{background:#172e50;color:white;padding:24px;border-radius:12px}.scroll{overflow:auto}p{line-height:1.65}'
    htmltext=f'<!doctype html><html lang="ko"><meta charset="utf-8"><title>Work13 연구 결과</title><style>{css}</style><h1>Work13 · CME MNQ 통합 AI 연구</h1><div class="status"><b>승인 전략 0개</b><p>168개 구성 · 1,008개 주 백테스트 · 비용 1/2/4배 · 5개 Purged WFO<br>실제 재학습·백테스트·재현 완료 / 독립 검증·운영 승인 false</p></div><p>전체 기간 기본 비용 양수 {s["full_positive_1x"]}개, 4배 비용 양수 {s["full_positive_4x"]}개. 기노출 2025년, 연속 NQ 대용 가격, 공개·수신 시각 가정과 최신 거시 스냅샷의 한계가 있습니다. 수익성 인증으로 해석하지 마십시오.</p><h2>같은 기간의 실험군 결과</h2><div class="scroll">{gs.to_html(index=False,float_format=lambda v:f"{v:,.2f}")}</div><h2>거래 100건 이상 탐색 후보</h2><p>테스트를 본 사후 순위입니다. 승인 목록이 아닙니다.</p><div class="scroll">{top[cols].to_html(index=False,float_format=lambda v:f"{v:,.3f}")}</div><h2>사전 고정 LightGBM h60 순수익 모델</h2><div class="scroll">{representative.to_html(index=False,float_format=lambda v:f"{v:,.3f}")}</div><h2>재현</h2><p>예측 묶음 {repro["prediction_cases"]}개, 주 백테스트 {repro["backtest_cases"]}개를 새 프로세스에서 재생했습니다. 자세한 시점 감사·학습 범위·한계·재실행은 동봉 REPORT_KO.md를 확인하십시오.</p></html>'
    (out/'Work13_Results.html').write_text(htmltext)
    print('REPORT_WRITTEN',len(audittext),len(htmltext),flush=True)

if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser();a.add_argument('--out',required=True);v=a.parse_args();run(v.out)
