# CME MNQ 2026 — 전체 개발 로드맵과 진행률 기준 (2026-10-16 KST)

> 목적: 사용자가 요청한 **매 작업 현재 단계/전체 진행률/단계별 진행률/완료 증거/차단 조건/다음 단계** 일관된 보고. 이 문서는 상태 측정 기준이며, 미래 작업을 완료했다는 선언이나 자동 주문 허가는 아님. 사용자 승인 없이 기존 risk/release/production 상태를 바꾸지 말 것.

## 0. 현재 프로젝트 요약 및 실측 증거

- 본선 대상/유일한 주문 상품: **CME MNQ (마이크로 나스닥100), 실제 허용 월물만**. NQ 연속선물은 **1m/5m/10m/15m/1h/일/주 분석용**이며 MNQ 주문/수익 목표를 대체하지 않음.
- 사용자 확정 D1 금융 NLP 구조화, D2 보수적 뉴스 shock/reversion Gating, D3 Ridge/Logistic+LightGBM/XGBoost 모델 비교, D4 진짜 NQ 연속선물 단기·중기·장기 분석 + MNQ 거래·PIT 정렬, D5 전략별 순기대효용 비교 + 독립 RiskGate, D6 **A안 핵심 정량 ML부터 견고하게 구현**. 세 가지 필수 보완점: 진짜 뉴스 시각/본문·수치 모델 자료, 뉴스 충격 지속/반전 판단, **소비된 966개 홀드아웃 재사용 금지/새 미노출 구간 확보**.
- 최종 완료된 Work: 2026-10-16 실행 코드 `afe649ed7645e7c9472109155bdf81c57eeceaea`, doc `3e86e79a7ff8a95c6557b6bcaa0427f8bc439fb4`, CI `38876932015` 4개 job 성공. 실제 MNQ 원본 54,000 1분, 탐색 53,994 1분, 완성 8,568개 5분/2,535개 15분, 연구행 BROAD 5,318 / CLEAN21 4,830, 실제 Ridge/Logistic 24모델, 시간순 WFO6, 이미 확인한 공통 Holdout966. 23/24 비용후 손실, 소폭 양수 1개 +$58은 2배 비용에서 음수. 고도화된 모델로 재튜닝한 뒤 해당 966 구간을 새로운 미노출 테스트로 위장 금지.
- 뉴스 `gold` 읽기전용 SQL/JSONL bridge 구현, 그러나 실제 과거 NewsItem export/정확한 수신시각 없음 => NEWS/FULL 실제 학습 미완; 실증 NLP/Gating 미구현.
- 현재 승인 운영 전략 **0개**, 실거래 주문 **0건**, 운영용 Stage1 PIT **BLOCKED**, 외부 LS DEMO/실계좌 접속 미승인. Stage1 engineering PASS와 실제 ML exploratory PASS는 긍정적이나 수익성/G0~G5 성공을 뜻하지 않음.
- 최신 **후속 A안 Work 지시서는 작성됐지만 본 문서 작성 시 신규 A안 Work 실행·완료는 확인되지 않음**: `AXIS2_STAGE2_CORE_ML_A_EXECUTION_ORDER_2026-10-16.md`.

## 1. 진행률 산식 — 엄밀한 성과확률이 아닌 *예상 공학/검증 마일스톤 달성률*

한 축 완료 여부를 직접 제공하는 가중 합산식: **전체 예상 개발·검증 진도 = ∑(가중치 × 각 영역 증거 기반 진도%) / 100**. 값은 추정치이므로 반올림해 5% 단위로 보고한다. 증거(코드/테스트/실제 데이터/CI/독립 검증)에 따라 갱신하되 해당 Work가 보고했다는 이유만으로 자동 100%로 만들지 않는다. 일시적인 실험 결과 수익성을 전체 개발 진도에 섞지 않는다.

| 영역 | 가중치 | 2026-10-16 베이스라인 추정 | 근거 / 남은 과제 |
|---|---:|---:|---|
| S0 Axis1 시계열·거시·NQ 시장 분석/대시보드 | 15% | 70% | 분석/수집/GUI 구조 있음, NQ 진짜 연속 분봉/PIT/장기 데이터 완전 인증 미완 |
| S1 Axis2 Stage1 데이터 수집·QA·PIT 연구 파이프라인 | 15% | 75% | Stage1 engineering PASS, broad MNQ archive 실데이터 탐색 가능, 전체 PIT/시계·롤 공식 인증 BLOCKED |
| S2 Axis2 Stage2 핵심 정량 ML(현재 신규 Work A 범위) | 20% | 45% | Ridge/Logistic 실제 24개/WFO 실행, 트리 실제 학습·dual NQ·새 미노출 평가 및 안정적 개선 미완 |
| S3 뉴스 금융 NLP + Shock/Reversion/Gating | 15% | 15% | Gold 뉴스 read-only bridge/숫자 스키마·오프라인 일부 안전 검증, 실제 뉴스 수집/추출 품질 및 학습 없음 |
| S4 B+ 전략 후보·독립 RiskGate·FakeBroker 통합 | 15% | 65% | 엔진·위험/손절/익절·C+·가상테스트/PG 오프라인 통과, 실데이터 승인 ML 기대효용 연결·종합 검증 미완 |
| S5 독립 OOS·실제 성과·G0~G5 출시 적격성 | 10% | 5% | 과거 966 테스트 소비, 새 blind OOS 없음, 승인 전략 0; 승인 속도/확률을 의미하지 않음 |
| S6 Axis3 호스팅·PG·LS DEMO 운영 준비 | 10% | 20% | PG CodeNode parity/차단·FakeBroker 중심, 클라우드 hosted/LS 실제 최종 주문 전송 및 리커버리 미인증 |

**가중 합산 약 45.25% → 현재 개발/검증 전체 진도 '약 45%' (정성 추정 오차 큼).**
**별도 이진 운영 상태**: G0–G5 전략 승인 **0개** / DEMO 주문 허가 **없음** / 외부 주문 **0건**. '약45%'는 수익률, 승률 또는 주문 준비율 **절대 아님**.
**신규 A안 Work 자체 진행률**: 문서 준비 완료; **실제 Work 실행 시작/완료 증거 없음**, 완료 퍼센트 미확인(0% 실행 확인). Work 실행 결과를 받으면 모델 적격성/실제 훈련/CI 수치에 따라 측정.

## 2. 신규 A안 Work 이후 우선 진행 작업 (실행 순서와 종속성)

### R0 — A안 Work 완료 증거 심사 (즉시)
- `AXIS2_STAGE2_CORE_ML_A_CLOSEOUT_2026-10-16.md`, 실제 코드/CI, 모델 pickle/json/bin 해시/학습행/타깃, Ridge+Logistic+LightGBM+XGBoost 진짜 fitted+reloaded, OOF/WFO·캘리브레이션, NQ 연결/없는 소스, 신규 미노출 holdout, FakeBroker/PG parity를 점검한다. 미완/실패 우선 수정. 단지 설치/CI/합성 피처 PASS != 실제 예측 개선. 실수익 후보 승인 없음.
- 개선이 없는 경우 복잡한 모델 채택 금지; 목표 재설정 또는 신뢰도 낮은 특징 제거. A가 현단계 '핵심 모델'의 통과 조건을 충족했는지 PASS/CONDITIONAL/BLOCKED.

### R1 — 데이터 범위·시각·원자료 완성 (Axis 1 ↔ Axis 2 Stage1)
- 공식/신뢰 가능한 NQ continuous 1m/5m(가능하면 6개월 이상), 일봉 MA200용 별도 200거래일 이상, 10/15/60m/일/주 집계; 원본 NQ 월물/롤·가격 보정·DST/세션/공백·contract별 거래량 확인. MNQZ26 및 이후 활성 MNQ 월물과 각 결정시각 paired quote/가격·실제 타깃 동기화. NQ는 short에도 참고, **거래/손절/성과 표적은 실제 MNQ**. NQ 데이터가 없으면 MNQ-only 실제 학습은 유지하고 결측 엄격 표시.
- Macro PIT actual publisher/receiver/revision/source 계보, 발표 전 컨센서스, 국면/신선도/101소스 eligibility, 분당 이용 가능성 엄격히 검증.

### R2 — 신뢰 가능한 뉴스 원문 수집·이벤트 데이터셋 (후속 뉴스 전문 모델 전제)
- Gold teammate `gold/macro-terminal` 뉴스 수집기를 읽기전용/허가된 export로 재사용. Telegram headline+**full body**+허용된 기사/IR 원문, source/event ID, dedup, published/actually received/corrected, edit/correction, publisher numeric claim/consensus. 과거 backfill을 과거 실제 수신으로 표기 금지. 수집 안 된 이벤트는 결측으로 처리.
- 금융 NLP의 숫자 추출/반박·가이던스·헤드라인-본문 불일치 등 전문가검수 테스트 세트, precision/recall/숫자 오류/abstention 측정. 0~100 중요도 ≠ MNQ 상승확률.

### R3 — 뉴스 충격/반등·시장 레짐 동적 Gating (D2 후속 확장)
- 완료된 NQ/MNQ 분봉을 event-time aligned; NORMAL→INITIAL_SHOCK→{REVERSION,CONFIRMED_SHIFT,UNCERTAIN}, 1/5/15/30/60분 충격 지속/되돌림 타깃, 변동성/횡보/금리/DXY 확인, 뉴스 방향과 실제 가격 반응 구분.
- 전문가(price/macro/news)의 계열별 forecast와 **train-window OOF만** 사용한 gating 학습, 뉴스 방향성 영향 상한의 별도 보수적 연구, missing/stale TTL/고중요 뉴스 전에도 NO_TRADE 허용, 유의미한 사건 표본 부족 시 모델 미승인. 헤드라인 한 건으로 포지션 뒤집기 금지.

### R4 — 전략별 기대효용과 완전 B+ 오프라인 가상실행 (D5)
- TREND/BREAKOUT/PULLBACK/MEAN_REVERSION/EVENT/NO_TRADE 독립후보의 MNQ 비용차감 순기대효용·불확실성·tail risk, regime·뉴스 충격 적합성을 같은 시간/기간에서 비교, 안전 RiskGate는 분리. FakeBroker 상시 stop-first, 부분체결, gap/슬리피지·마진/수수료, PnL/MDD/CVaR, 초기 E0 -6/-10, 주당 2회 가능 조건과 강제거래 차단, 실거래 MNQ 계약 허용목록. PG native parity.
- 변동성과 레짐에 따라 서로 다른 전략이 결정되더라도 같은 뉴스의 빠른 flip 방지, 기존 포지션 청산·대사→C+ 새 전략 검토.

### R5 — 독립 최종 평가·모델/전략 승인 심사 (G0–G5)
- 이미 소비한 966 구간의 재사용 금지. 미노출 역사 데이터 존재 입증 또는 새로운 Forward/Paper 시점 수집 후 평가. 시간순 nested WFO→sealed new holdout, 보정, 섹터/롤/이벤트/마진·비용 스트레스(1/2/4x), 불리한 체결, independent robustness/risk 비교. 백테스트에서 23/24 손실이었다는 사실을 기준선으로 남김.
- 증거 없으면 INSUFFICIENT_EVIDENCE / 승인전략0이 올바른 결과; 통과해도 별도 릴리즈/사용자 승인.

### R6 — Axis3 클라우드 PG·LS DEMO 접속 전 준비, 주문 없이 리허설
- PG hosted 실제 동작/24시간 event loop/상태영속/leader fencing/재시작/데이터 장애/대사, 모의 채널에서 정확한 **MNQ 월물 allowlist**의 진입·청산·보호 stop/TP·정정 거부 테스트. 해당 계좌의 LS API 권한/상품/증거금/공식 룰/주당 2회 인정 기준 확인.
- **2026-10-19 이후도 자동 주문 활성화 금지**. 별도 사용자 명시승인과 사전 안전 심사 이전엔 DEMO 계좌 접근·주문/취소/정정/position-changing 불허. 실계좌 평생 금지.

### R7 — 사용자 승인 후 대회 운영 (별도 미래 단계)
- 정식 승인된 시스템 한 개만 실행, MNQ-only, 시세·포지션·미체결·계좌 DD·MDD·주간 인정 매매 모니터, 뉴스 PIT 상태/NO_TRADE 이유, 안전 일시중단/kill, 일/주 단위 성과 리뷰, 실패 시 오더 락과 수동 재평가. 사용자 승인 없는 자동 본선 진입·주문은 하지 않음.
- 대회 2026-10-19~2026-11-13 일정, 주당 2회 자격요건은 확인된 공식 규정 하에 추적, 비적격 거래 강제 불가.

*일정은 우선순위와 의존성이지 오늘/이번 Work에 모든 실증 데이터와 승인까지 완료될 것이라는 약속이 아니다. R1~R3의 수집/해시 파이프라인과 R6의 코드 수준 안전 테스트는 독립적으로 병렬 추진할 수 있지만 외부 주문은 승인 전 불가.*

## 3. 앞으로 모든 진행 보고서에서 표시할 공통 형식

> **현재 단계:** S2 Axis2 Stage2 — 핵심 정량 ML / R0 다음 A Work 실행·결과 검증 대기  
> **전체 개발·검증 진도:** 약 45% (추정, 가중 합산, 기준 2026-10-16)  
> **현 단계 진도:** S2 약 45% (기존 24개 linear 실제 학습/WFO까지) / **새 A Work 진행 증거 미확인**  
> **전략 승인:** 0개 / **외부 주문:** 0건 / **운영 PIT:** BLOCKED  
> **이번 작업 완료:** 검증된 코드·데이터·모델·CI·commit 증거  
> **이번 작업 미완:** 실제 차단·외부 데이터·독립 OOS  
> **바로 다음 행동:** 구체적인 상위 우선순위 한 가지와 완료 기준

새 Work 결과를 받은 즉시 해당 보고의 코드·실제 모델 훈련·날짜·테스트·브로커 로그를 확인하고 수치를 갱신한다. 근거가 없으면 '보고 없음'으로 표기하며 퍼센트를 자동으로 올리지 않는다. 모델 백테스트 +수익도 운영 승인과 독립.

## 4. Sources of truth
- docs/competition2026/WORK_HANDOFF.md
- docs/competition2026/AXIS1_AXIS2_BPLUS_VALUEUP_DECISIONS_AND_AUDIT_2026-10-16.md
- docs/competition2026/AXIS2_STAGE2_CORE_ML_A_EXECUTION_ORDER_2026-10-16.md
- docs/competition2026/AXIS2_STAGE1_STAGE2_REALDATA_CLOSEOUT_2026-10-16.md
- docs/competition2026/CHAT_CONTINUITY_CHECKPOINT_2026-10-16_REALDATA_CLOSEOUT.md
- docs/competition2026/AXIS2_STAGE2_BPLUS_IMPLEMENTATION_2026-10-16.md
