# B+ 정량 ML 구현·검증 — 2026-10-16

**판정: OFFLINE_QUANT_RESEARCH_IMPLEMENTED / REAL_MODEL_ADOPTION_BLOCKED.** 실제 수치 파이프라인·sklearn 학습·교정·WFO·Shadow·API·관제를 실행했다. Stage1 BLOCKED, 실데이터 모델 채택 0, 검증 레지스트리 0, 외부 주문/계좌 접근 0이다. 합성 QA 성과는 시장 수익성 증거가 아니다.

시작/구현 부모 HEAD: `3250e0f9b61e3c248ea1629e6b2b146f3fc23e81`. 요구된 WORK_HANDOFF·정량 증거 계약·B+ 구현/설계·Stage1 최종 문서를 먼저 확인했다. 원본/동결 모델, NASDAQ100 및 팀원 브랜치는 변경하지 않는다. 기존 B+ v2 위험/확인/체결 코드는 재사용한다.

## 실제 구현

| 영역 | 코드/행동 | 경계 |
|---|---|---|
| 통합 계약 | `quant/contract.py`, `pipeline.py`, `dataset.py`: 132개 수치 특징 사전, 타입·단위·해시·소스·변환/수정 버전, 발표/수신/가용시각, 결측 마스크 | 자료 없음은 null, UNKNOWN_RECEIPT·추정 수신·stale·충돌 제외 |
| NQ 특징 | `features.py`: 완료 NQ 5분·UTC 15분/1시간 집계·외부 완료 일봉; 기존 MA20/50/100/200·BB·Fib·확정 pivot 추세·거래량·MACD 재사용 | 불완전/공백/segment·roll 경계 보호. MNQ/Yahoo를 검증된 NQ 입력으로 바꾸지 않음 |
| 매크로/실적 | 금리·DXY·VIX/VXN·금·은·WTI·NG·유동성/신용·CPI/PCE/고용/FOMC·EPS/매출/가이던스/AI capex의 수치 envelope | 기존 Axis1 설명 분석에 역사 PIT/수신 권한을 자동 부여하지 않음. 입력 이력은 별도 필요 |
| 뉴스·이벤트 | `news.py`: 버전 고정 추출 인터페이스, canonical 사건 중복 제거·동일 수정본 충돌 격리, 지표 실제-당시 컨센서스, 30/90일 known-at 시나리오 | NLP 추출 모델/실시간 구독을 구현·인증했다고 주장하지 않음. 추출 점수/시장 반응/확률 분리 |
| 학습 | `learning.py`: Ridge/Logistic 실제 학습, 5/15/60분, 학습 내부 순서형 튜닝·특징 선택·median+mask·표준화, 별도 sigmoid 교정·잔차 90% 구간·불리 이동 Ridge head | 90% 구간은 시계열 조건부 보장 아님. 독립성/분포 이동·교정 성능 재검증 필요 |
| 검증 | 공통 WFO/홀드아웃 4 ablation, 비용·2배 비용·순복리·MDD·CVaR·Brier·MAE/커버리지; NO_TRADE/상시롱/모멘텀 기준선 | close-to-close 비중첩 연구 비교이며 실제 체결/보호주문 백테스트 아님 |
| 홀드아웃 | 기존 HoldoutLedger 재사용 + 시간 표본 예약 | 학습 데이터/계획 해시 변경·동일 UTC의 다른 문자열·수신 지연 변경·이미 노출된 타깃 구간 중첩으로 홀드아웃 재사용 불가. 평가 중 실패 시에도 예약 창은 소모됨 |
| 레지스트리·엔진 | 검증 전 연구 JSON 모델은 별도, 실제 PIT+교정/불확실성/ablation 심사+G0-G5+비용 스트레스+증거/모델/보고서 해시가 맞아야 VALIDATED_SHADOW 등록. 기존 selector에는 RESEARCH 후보 전달 | 출시/5분 확인/C+/위험을 우회하지 않음. 현 모델은 전부 미승인·FLAT0 |
| 실행 우선순위 | `run_shadow_cycle`은 기존 엔진 hard exit·대사·위험 처리 후 수치 추론/감사 기록. 잘못된 ML 입력도 기존 stop을 지연하지 않음 | -6/-10·주간2·신호 재사용 방지·stop/TP 변경 없음 |
| PG·관제 | JSON 선형 추론 소스 그대로 CodeNode 패리티, `/api/v1/trading/bplus/numeric`, Next `/trading` 수치 비교/해시 표시 | hosted PG/전체 학습/트리 모델 이식·실시간 뉴스 수신 성공 아님 |

## 실제 데이터 적격성

기존 실제 산출물을 다시 수집하지 않고 읽었다: 1분 31,809 / 5분 6,356 / 15분 2,116행. 원본 해시와 열/행 수를 요약 JSON에 기록했다. 기존 공개 발표 기준 CPI 2개 결합은 보존하지만 측정된 과거 시스템 수신과 NQ 연속 분봉 적격성을 뜻하지 않는다. 신규 ML의 검증 적격 실데이터 특징 **0개**, 실제 모델 학습 시도 **없음**. LS 시간/특별 세션/롤/무거래 정책, 검증된 NQ 장기·분봉 및 MNQ 실행 연결, 과거 뉴스/컨센서스/기업 IR 수신·정정 이력이 차단 조건이다.

기존 31입력 동결/Part6·7의 5일·10일 모델은 변경하지 않았고 5분/10분 신호로 쓰지 않았다. 실제 NQ/MNQ/뉴스를 합성 데이터로 대체해 승인한 모델은 없다.

## 합성 학습·ablation 실행 결과

명시적 합성 868행, expanding WFO 2블록, 별도 홀드아웃 174행. 최대 타깃 60분=12봉, purge12+embargo12와 별도 calibration60행/내부 purge 적용. 4조합×2모델×3구간=24비교, 각 동일 fold/홀드아웃 사용. 실제 G2 제안의 5블록·실측 거래/이벤트·다중검정 보정 조건은 충족하지 못하며 승인 불가.

132개는 구현된 특징 계약의 크기다. 이 합성 학습은 실제로 관측된 7종 특징을 사용했으며, 완료 다중 프레임 생성 예제에서는 132개 중 51개가 관측되고 나머지는 null이었다. 모든 특징군의 실데이터 학습이 완료됐다는 뜻이 아니다.

**아래 값은 합성 QA의 소프트웨어 출력이다. 실제 수익·확률 인증으로 사용 금지.** 홀드아웃 값을 보고 조합을 선택하지 않으며, 선택 후보는 WFO만으로 미리 고정했다. 뉴스/매크로를 자동 채택하지 않는다.

| 분 | 조합 | 모델 | WFO 평균 순수익/거래 | Holdout 순수익/거래 | MDD | CVaR95 손실 | Brier |
|---|---|---|---:|---:|---:|---:|---:|
| 5 | TECHNICAL | ridge | 0.0000563 | -0.0000065 | 0.0114865 | 0.0013096 | 0.2521664 |
| 5 | TECHNICAL | logistic | 0.0000552 | 0.0000436 | 0.0073220 | 0.0012028 | 0.2510575 |
| 5 | TECH_MACRO | ridge | 0.0000906 | -0.0000038 | 0.0101780 | 0.0013054 | 0.2529879 |
| 5 | TECH_MACRO | logistic | 0.0000809 | -0.0000042 | 0.0096852 | 0.0012514 | 0.2509009 |
| 5 | TECH_NEWS | ridge | 0.0000564 | -0.0000370 | 0.0130377 | 0.0013096 | 0.2480720 |
| 5 | TECH_NEWS | logistic | 0.0000822 | -0.0000541 | 0.0130324 | 0.0012806 | 0.2487840 |
| 5 | FULL | ridge | 0.0000822 | -0.0000099 | 0.0113243 | 0.0013054 | 0.2482328 |
| 5 | FULL | logistic | 0.0000978 | -0.0000905 | 0.0139536 | 0.0012806 | 0.2488910 |
| 15 | TECHNICAL | ridge | 0.0002669 | 0.0003011 | 0.0050743 | 0.0021115 | 0.2501748 |
| 15 | TECHNICAL | logistic | 0.0001219 | 0.0002523 | 0.0091071 | 0.0023001 | 0.2432687 |
| 15 | TECH_MACRO | ridge | 0.0001600 | 0.0000712 | 0.0050871 | 0.0024264 | 0.2440952 |
| 15 | TECH_MACRO | logistic | 0.0000404 | 0.0000476 | 0.0072535 | 0.0025077 | 0.2452891 |
| 15 | TECH_NEWS | ridge | 0.0000448 | 0.0000783 | 0.0088289 | 0.0023811 | 0.2544981 |
| 15 | TECH_NEWS | logistic | 0.0000555 | 0.0002650 | 0.0066693 | 0.0019828 | 0.2453164 |
| 15 | FULL | ridge | 0.0000849 | 0.0000935 | 0.0064292 | 0.0024870 | 0.2478449 |
| 15 | FULL | logistic | 0.0002394 | -0.0000652 | 0.0101860 | 0.0029500 | 0.2429579 |
| 60 | TECHNICAL | ridge | -0.0000590 | 0.0000635 | 0.0081735 | 0.0048061 | 0.2406346 |
| 60 | TECHNICAL | logistic | 0.0006537 | -0.0002858 | 0.0081575 | 0.0044513 | 0.2372911 |
| 60 | TECH_MACRO | ridge | 0.0005737 | -0.0010010 | 0.0184472 | 0.0067840 | 0.2670793 |
| 60 | TECH_MACRO | logistic | 0.0004127 | -0.0011010 | 0.0184472 | 0.0067840 | 0.2482415 |
| 60 | TECH_NEWS | ridge | 0.0001435 | 0.0000635 | 0.0081735 | 0.0048061 | 0.2392393 |
| 60 | TECH_NEWS | logistic | 0.0005768 | -0.0006927 | 0.0119067 | 0.0051781 | 0.2364395 |
| 60 | FULL | ridge | 0.0001360 | -0.0010010 | 0.0184472 | 0.0067840 | 0.2550712 |
| 60 | FULL | logistic | 0.0004034 | -0.0011010 | 0.0184472 | 0.0067840 | 0.2459703 |

WFO상 5분 FULL/Logistic이 기술 단독 대비 소폭 나았지만 이는 인위적 자료의 후보 선택뿐이다. 15·60분은 기술 단독이 남았으며 새 특징군을 강제로 넣지 않았다. 모든 실제 모델 채택은 0. LightGBM/XGBoost는 검증 실데이터 5,000행 연구 후보 조건을 충족하지 않아 SKIPPED이며 실제 학습·비교·이식은 미실행이다. 코드에는 적격성/설치 판정이 있으며 트리 학습/내보내기는 후속 개발 사항이다.

## 실행·테스트 증거

- Python trading **231개**(기존191 + 정량40) + Stage1 **26개**, 합계 **257개 통과**. 미래 시각/정정/오래된 기간 수정·수신 미상/추정치·뉴스 중복/충돌·감성 vs 반응·컨센서스 사후정보·집계/롤·타깃·학습 전 추론·변조·합성 등록 거부·결정 재현·hard stop 우선·API·홀드아웃 재사용을 검증했다.
- 기존 백엔드 **244개 통과**, 로컬에 없는 과거 Git 객체 동결 비교 1개 제외. CI는 전체 이력으로 원래 검사를 수행한다.
- Next **58개 통과**, 타입검사·production build 통과. 실제 확률·승인/실행 값을 위조한 API 응답을 관제 스키마가 거부한다.
- 실제 ProgramGarden2.6.5 CodeNode 새 **4개**(정상·모델 변조·특징 변조·학습 전 시점) 통과. 기존 B+12·v1 9개는 변경 없이 CI 회귀한다.
- 2회 실행의 보고서/모델/특징/Shadow/사전/요약 **6개 파일 SHA256 모두 동일**. 별도 빈 전략 레지스트리 Fake 엔진에 정상 추론을 연결해 FLAT0·체결0 확인. 이 결과로 체결 수익성을 주장하지 않는다.
- 로컬 Playwright는 Chromium 파일 부재로 4개 실행 실패. API/프로덕션 서버는 구동됐지만 브라우저 성공이 아니다. GitHub CI에서 설치 후 4개를 검증한다. 사용자 PC에 직접 접근하지 않았다.

첫 코드 `f5dbba6`의 CI38864636038에서 경량 매매 환경의 새 API 단위 테스트가 전체 대시보드/pandas를 불러와 실패했다. `d7457ec`에서 기존 방식대로 라우터 단위로 분리했으며 전체 앱·브라우저 검증은 유지했다. 원시 envelope→학습 rows 실행기와 고정 수신 지연/label_start 검증을 추가한 최종 코드 CI는 아래에 기록한다.

## 재현

```bash
python -m pip install -r requirements-dev.txt -r requirements-mnq.txt
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python -m pytest -q tests/trading tests/test_axis2_stage1.py
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python -m services.trading.bplus.quant.qa --output data/runtime/competition2026/numeric-qa
# 실제 Stage1 원본이 로컬에 있을 때만 추가: --actual-stage1 data/runtime/competition2026/stage1_abc/release
python -m services.trading.bplus.quant.pipeline --input raw_numeric_envelope.json --output numeric_snapshot.json
python -m services.trading.bplus.quant.dataset --input raw_dataset_envelope.json --output data/runtime/quant-dataset
# 검증된 연구 입력 준비 이후. BLOCKED manifest로 실제 학습 시도하면 거부:
python -m services.trading.bplus.quant --input rows.json --manifest manifest.json --scope REAL_PIT_REVIEWED --ledger holdouts.sqlite3 --output research-output
# requirements-programgarden.txt는 별도 환경에 설치
python scripts/validate_bplus_numeric_programgarden.py
cd terminal && npm test && npm run typecheck && npm run build && npx playwright test
```

입력 계약: `pipeline.py`의 envelope는 decision_time_utc, nq_5m/nq_daily(PriceObservation), external(Cell), news(NewsFact), scenarios(ScheduledScenario)만 허용한다. dataset 실행기는 원시 NQ/MNQ·일봉·외부 수치/뉴스/시나리오에서 동일 결정시각별 features와 별도 labels를 자동 생성한다. 고정 decision_delay_seconds(0~300초 미만)와 label_start_utc를 기록하고, 완료 봉의 수신 후에만 특징에 넣는다. 단일 MNQ를 NQ_CONTINUOUS로 바꾸면 안 된다. 생성 manifest는 훈련 승인을 부여하지 않으므로 별도의 검증 manifest가 없으면 실제 훈련은 거절된다. ML rows는 결정시각·source_scope·hash가 있는 features snapshot·구간별 labels를 포함한다. 미래 타깃은 features에 넣지 않는다. source hash를 포함한 외부 실데이터·학습 산출물은 ignored runtime에 저장하고 원본/대용량 자료는 GitHub에 추가하지 않았다. Git에는 코드·사전·소규모 합성 fixture/검증 요약만 저장한다.

## 다음 우선순위

1. 독립 공급자 명세로 Stage1 LS 시각/세션/롤을 해결하고 NQ 연속·실제 MNQ의 동기 데이터 및 과거 실제 수신 이력을 확보한다.
2. 뉴스 canonical event resolver/NLP 추출기·기업 공시/컨센서스 빈티지를 실측 평가한다. 현재는 명시적 추출 인터페이스이며 자동 추출 품질 인증은 아니다.
3. 충분한 독립 OOS 블록·이벤트·체결 비용으로 학습/교정/구간 커버리지/다중검정·증분가치를 검증하고 G0-G5와 별도 출시 심사를 받는다. 트리 후보는 그 이후 비교한다.
4. 승인 모델의 실제 Shadow 장기 운행·PG hosted 이식·공식 주간 인정 규칙을 검증한다. 모든 대회/실계좌 주문은 별도 활성화 승인 전까지 계속 금지한다.

## 최종 GitHub CI · 납품 확인

최종 실행 코드 **`30c1a9ab1cc25c5f7c5fe3077a25209fe8cdef69`**, [CI 38865299456](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/actions/runs/38865299456)는 **4개 job 모두 SUCCESS**다. job 로그를 직접 읽어 Python 매매 **231**, Stage1 **26**, 전체 Git 이력 백엔드 **245**, Next **58**, 실제 Chromium **4** 통과를 확인했다. 타입검사·프로덕션 빌드·실제 ProgramGarden CodeNode 기존9+B+12+정량4 사례가 통과했다. 로컬에서 누락됐던 frozen Git 객체 비교도 CI245에 포함되어 성공했다. [기계 CI 영수증](bplus_numeric_ci_results_2026-10-16.json).

커밋 내역: `f5dbba6` 핵심 수치/학습/Shadow 구현 → `d7457ec` API 단위 테스트의 경량 의존성 분리 → `192b2bc` 원시→학습행·수신 지연 실행기 → `30c1a9a` UTC 동치/노출된 타깃 중첩까지 홀드아웃 잠금. 최종 보고/CI 영수증만 추가하는 후속 문서 커밋은 이 코드의 테스트 결과를 기록한다.

별도 CLI 확인: 원시 스냅샷 생성(관측11/계약132), 원시65개 5분 NQ/MNQ에서 공통 타깃을 가진 합성 학습행 **19개** 생성(훈련 승인 false), 전체 합성868행 학습 CLI 실행 성공. 학습 CLI 보고서 해시 `e8e2f736310fd5c315f2df51839a38f57eb7572ea569f2f3b48c4584b3989b92`는 QA 실행 결과와 일치했다. 소규모19행 데이터로 별도 성능을 주장하지 않는다.

개발 변경은 지정 브랜치의 **27개 파일**(최종 CI 영수증 추가 후28개)이며, 원본 대용량 데이터/동결 모델 경로 변경은 없다. 입력 원본은 보존하고 실제 학습/PIT 인증은 BLOCKED, 실제 모델 채택0, 실데이터 교정 확률 없음, 외부 주문/취소/정정/포지션 변경/계좌 접근0을 유지한다. 뉴스 추출 품질·검증된 실제 NQ/MNQ와 수신 이력·OOS/체결/출시·hosted 권한이 다음 차단 조건이다.
