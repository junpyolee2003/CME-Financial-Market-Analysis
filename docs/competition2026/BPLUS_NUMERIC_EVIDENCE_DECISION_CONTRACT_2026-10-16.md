# B+ 최상위 추가 요구사항 — 전 데이터 정량화·재현 가능한 수치판단 계약
작성: 2026-10-16 KST | 사용자 직접 확정 지침 | **설계 추가 요구 / 운영 모델 검증 미완**

> **사용자 원칙:** “우리의 매매 트레이딩은 결국 모든 데이터들을 수치화해서 판단에 사용하는 거야. 뉴스같은 것도 점수화해서 판단하는 거고 인간처럼 그때마다 갑자기 생각 바꾸고 그런건 없어야 해. 철저히 숫자 기반인 거지, MA든 거래량이든 뭐든.”
>
> **범위:** 매크로/기술적 지표/뉴스/이벤트/기업 실적/정치·선거/계좌·체결/전략 상태를 포괄하는 최상위 **의사결정 데이터 계약**. 본 문서만으로 새 모델을 승인하거나 거래 권한을 부여하지 않음. 기존 G0~G5, -6%/-10%, 손절·익절·주간 2회·C+를 그대로 유지.

## 1. 원칙: 텍스트가 직접 주문하지 않는다

1. **모든 판단 관련 사실을 버전·시각·출처가 있는 타입화된 정량 feature로 변환.** 뉴스 원문·이미지·정책 발표·FOMC 회견 등 비정형 입력은 전처리·분류/추출 모델을 통해 숫자 또는 검증된 범주형 feature로 인코딩. 원문은 감사 증거로 보관하지만 원문의 **자의적 서술이 직접 LONG/SHORT/FLAT, 청산, 위험률을 결정할 수 없다**.
2. 모델/규칙/가중치/정규화/결측 처리/임계값/후속 액션은 **학습·검증·승인·버전 고정된 정책**이 결정. 매 주기마다 LLM이 자기 생각으로 새로운 가중치·뉴스 중요도·손절폭·리스크 한도를 임의 변경 금지. 수정된 모델·가중치는 재학습·G0~G5 및 별도 출시 승인 필요.
3. **같은 as-of 입력, 동일 모델/파라미터 버전, 동일 계좌/브로커 상태 → 동일 점수와 동일 의사결정**이 재현되어야 함. 새로운 정량 증거가 들어오면 승인된 변환식과 threshold만 따라 갱신; 발표 직후 급변동·되돌림에 반응하더라도 무계획적인 방향 변경 불가.
4. 숫자 점수 = 검증된 상승/수익 확률이 아니다. **raw feature, 정규화 z-score, heuristic rating, class probability, calibrated probability, OOS net edge, uncertainty, confidence interval**를 서로 별도 타입/필드로 저장. 교정된 확률/기대수익 근거가 없으면 None/UNVALIDATED. 가짜 확률/중립 0/지어낸 뉴스 점수로 주문 통과 금지.
5. 단순 score 가중합뿐 아니라 **비선형 모델·계층화된 레짐·이벤트 시나리오·시계열 분석** 연구 가능. 단 **정량 결과의 인과적 데이터·버전·OOS 근거 필수**. 높은 모델 복잡도가 승인 이유가 아님.
6. AI가 만들어낸 **설명 문장**은 이미 결정된 수치·이유 코드를 사용자에게 설명하기 위한 후처리다. 설명 문장이 거래 상태를 되돌려 수정할 권한은 없음.

## 2. 수치화할 특징군 (예시, 최적 수치/부호/가중치 미확정)

| 군 | 시점 보존 정량 특징 및 조합 예시 | 주의 |
|---|---|---|
| NQ 연속선물 일봉·분봉 | 수익률/기울기·MA20/50/100/200 이격을 ATR로 정규화, 볼린저 %B/폭, MACD histogram/변화, 피보나치·인과적 추세선 거리, ATR/실현변동성 | 완료봉·롤 보정·충분한 이력/계약 시점 검증 |
| NQ/MNQ 가격·거래량 | 상대 거래량(동일 세션 시간대 비교), 가격 돌파 강도, 5분 1~3 완료봉, 세션·갭·호가·스프레드·슬리피지 | 실제 주문/손절/익절은 MNQ 월물, NQ 연속 가격 직접 주문 금지 |
| 매크로·교차자산 | 금리/DXY/VIX·VXN/금·은·WTI·NG 변화 및 시계열 surprise, 자산 간 동행·괴리, 레짐, 빈티지·가용시각 | PIT 결측/수정 자료 방지, 기존 설명형 Macro를 검증된 5분 예측확률로 오인 금지 |
| 경제 발표 | CPI/고용/FOMC 등 예상치·발표치 차이, 과거 surprise 분포 표준화, 구성요소/정책 변화, 발표 전 기대 불확실성 | 발표 전 actual 정보 사용 불가; 정확한 발표 및 **수신**시각 필수 |
| 기업 실적 | EPS/매출/가이던스 surprise, 가이던스 상향·하향 크기, 기업의 NQ 영향 비중, 이후 지수/금리 반응 | 공시/회의 콜의 여러 공개시각·중복 기사 구분, 허위 정밀도 금지 |
| 정치·중간선거·지정학 | 이벤트 유형/중요도/예상 상태의 수치 또는 범주 인코딩, 정책/수급·금리 채널에 대한 관찰된 지표, 시나리오 불확실성 | 단일 정파/선거 결과에 임의 부호 고정 금지; 희소 사례는 검증 부족 표시 |
| 뉴스(비정형) | 출처 신뢰·원문 공개·수신·정정·중복 뉴스 ID, 관련도, 주제/기업/섹터, sentiment/impact 분리, 방향 불확실성, 사건 magnitude, 신선도·news clustering, 사실-루머 구별 | NLP/LLM은 **정해진 스키마로 추출·수치화하는 도구**; 텍스트 직감·자유 서술에서 매매 명령 생성 금지 |
| 이벤트 시장 반응 | 발표 전후 NQ 수익률/ATR 정규화, 되돌림 비율, 변동성·거래량·금리/DXY 동행, 반응 지연 | 최초 shock가 기존 포지션 청산 명령이 아님; HARD exit 먼저 |
| 계좌·전략 운영 | DD vs E0, MDD peak-to-trough, open/pending risk, 비용, 마진, weekly qualified trades, 전략별 OOS expected net utility/CVaR/uncertainty | 독립 강제 리스크 제약은 점수로 완화 불가 |

예) CPI surprise = (실제치 - 당시 컨센서스)/당시까지 추정한 surprise 변동성. 이는 **정의의 예**이며 5분봉 NQ 수익 방향·확률을 즉시 뜻하지 않는다.
뉴스 모델의 direction score는 **해당 이벤트가 NQ에 미치는 영향과 observed NQ reaction을 따로** 모형화하고, outcome label은 미래 구간을 사용하되 훈련/검증 타깃으로만 사용한다.

## 3. 뉴스→수치 벡터→정량 판단: 실행 단계

1. **INGEST:** 공식 발표·기사·기업 IR·경제캘린더·이벤트 본문 수집, immutable 원문/hash/source/published_at/received_at/corrected_at 기록. 재배포/중복 기사로 뉴스 건수와 확신을 과대계산하지 않음.
2. **EXTRACT:** 버전 고정된 스키마 추출기로 entities/event type/time/claim/value/forecast/actual/rumor/unknown을 타입화. 숫자 없는 주관적 묘사도 범주형/벡터로 인코딩하되 *모델의 신뢰도와 정합성/오류 가능성*을 별도로 기록.
3. **FEATURE:** surprise, standardized impact, relevance, source confidence, time decay, market response, cross-asset confirmation, news clustering 등 정량 벡터 생성. 동일 경제 이벤트/기업 실적 기사가 많아도 하나의 독립 사건으로 중복도 보정.
4. **MODEL:** 고정 모델 버전이 상태/레짐별 상대 방향 편향과 검증된 NQ 분포·expected net edge, tail risk, calibration/uncertainty를 평가. 숫자 가중치는 사전 등록된 학습/검증 산출물만 사용. **LLM 추론 결과만으로 calibrate된 확률 주장 금지.**
5. **SELECT:** 별도의 G0~G5 승인 전략 selector가 5분 확인/실제 MNQ 월물/주간 2회 정책/거래비용/독립 계좌 RiskGate를 충족하는 후보 가운데 최적 후보를 평가. **긴급 HardStop/HardTP는 모든 뉴스 업데이트보다 우선.**
6. **AUDIT:** 모든 decision에 data_rev, model_rev, params_rev, feature_vector_hash, numeric score/units, thresholds, calibration version, asof, reason_codes, chosen/blocked candidate, actual fills를 기록해 재연 가능하게 함.

## 4. '갑자기 생각 바꾸지 않는다'의 정확한 구현

- **입력이 바뀌면 판단을 갱신할 수는 있다.** 다만 동일 입력으로 arbitrary 방향 변경 금지; 모델 버전/승인된 threshold·hysteresis/debounce·후속확인 정책 고정.
- 발표 직후 Initial Shock→Reversion/Confirmed Shift 정량 상태 전이. 승인된 early exit predicate가 충족되지 않았고 hard trigger가 발동하지 않았다면 기존 보유분을 뉴스 헤드라인 하나로 충동 청산/전환하지 않음.
- 새 directional signal이 생겨도 기존 포지션 청산·체결 대사 → C+ 전체 재분석 → 새 setup_id/signal_id 및 별도 리스크 승인.
- 불확실성/결측/시간 도착 순서 오류/뉴스 중복/모델 미승인 상황에선 **숫자를 날조하는 대신 UNVALIDATED / NO_TRADE 또는 기존 포지션 보호 관리**.
- **위험 -6% SOFT_PAUSE / -10% HARD_LOCKOUT, 불변 hard stop/final hard target**은 재추정된 점수/뉴스 중요도와 무관.

## 5. 수락 테스트 및 현행 Work B+ v2와의 gap

TNUM01 같은 as-of snapshot + 같은 승인 model/params + 같은 broker/equity → bitwise 동등한 feature hash, score, side, quantity, reason.
TNUM02 중요한 뉴스 새로 도착 → 당시 이후만 새 특징 적용, 이전 결정 history 불변, 다음 결정은 정해진 수치 함수를 통해서만 갱신.
TNUM03 미래 기사/발표/정정은 과거 의사결정에 들어가지 않으며 가용시각 unknown이면 model approval 금지.
TNUM04 동일 사건 중복 기사·반복 배포에서 이벤트 영향/확신을 중복 가산하지 않음.
TNUM05 sentiment sign과 NQ 관측 반응이 다르면 임의 한 방향 추론하지 않고 검증된 joint quantitative model 및 불확실성 표시.
TNUM06 같은 속보로 연속 롱/숏 flip 주문 발생 금지, 검증된 hysteresis/5m confirmation/이벤트 fast-policy 또는 C+ 재분석 필수.
TNUM07 중요한 뉴스가 와도 기발동 HardStop/HardTP나 -6/-10 RiskGate 변경·연기 불가.
TNUM08 모델 미승인/원자료 가용시각 결측, calibrator 없음, strategy edge 미입증 → 임의 점수·가짜 확률로 'approved' 승격 금지.
TNUM09 수치 feature 중복(MA·MACD/기사 군집·중복 매크로)을 진정한 독립 증거로 중복 가산하지 않음. Ablation/Baseline으로 news·macro·technical 개별 incremental value 연구.
TNUM10 event별 macro/news score·실제 trade quote·stop/target·risk quantity와 model/feature version, 이유 코드가 dashboard/replay에서도 재현.

**현재 저장소에서 확인한 사실(2026-10-16):**
- Work B+ v2: 기술지표 수치화, 기본 정량 selector, 이벤트 as-of 기록·급등락 되돌림 상태, 합성 Fake/PG/CI는 구현·테스트 완료.
- 그러나 services/trading/bplus/context.py는 뉴스/매크로 기존 Axis1 **설명 문맥**을 가져오며 historical_pit_verified=False, forecast_probability=None, trade_eligible=False. Layer.bias는 -1/0/+1 기술 상태이며, 이것을 학습된 5분 수익 확률로 해석하면 안 됨.
- services/trading/bplus/policy.py의 계수 및 technical.py의 후보 손절배수 등은 **연구/QA용 정해진 수치**, 실데이터로 학습·OOS 최적화한 모델이 아님.
- B+ v2 Work 보고서: **OFFLINE_IMPLEMENTED_AND_TESTED / REAL_STRATEGY_APPROVAL_BLOCKED**. Stage1 BLOCKED, 실데이터 승인 전략 0개, 브로커 주문 0건. 실데이터 PIT 적격 NQ+뉴스+매크로 및 OOS 모델 학습/교정과 전체 B+ 비교가 남음.
- 다음 개발에서는 '뉴스 읽는 LLM'을 직접 매매 엔진에 붙이는 것이 아니라 **이 정량 특징 생성·시계열 학습·검증·모델 등록 계층**을 개발/테스트하고 그 결과를 기존 승인 전략 selector에 공급해야 함. 미검증이면 shadow/NO_TRADE, 주문 잠금 유지.

## 6. Work 우선순위 제안

P0: source-time/PIT 감사 가능한 뉴스/이벤트/경제 발표의 numerical feature schema + 수치/결측/중복/정정 tests.
P1: NQ 연속선물-실제 MNQ 월물 시점정렬·긴 연속 이력/일봉 MA200·거래비용/체결 타깃 계약.
P2: macro/tactical/news/technicals **동일 horizon** 대상 walk-forward 학습·확률 calibration/uncertainty 및 baseline/ablation 연구, 다양한 텍스트 모델·전통 ML 대조. 확률인 척하는 휴리스틱 점수 금지.
P3: immutable decision replay/hysteresis/flip-control numeric state, risk+selector+weekly Governor wiring; TNUM01~TNUM10.
P4: 충분한 실증 승인 전 shadow-only; 검증/사용자 활성화 없이는 실제 LS DEMO 및 실계좌 주문 금지.

**상위 설계/Work 로그의 역사적 구현 판정은 덮어쓰지 않고, 새로운 사용자 요구사항과 아직 미구현인 부분을 구분하여 저장한다.**
