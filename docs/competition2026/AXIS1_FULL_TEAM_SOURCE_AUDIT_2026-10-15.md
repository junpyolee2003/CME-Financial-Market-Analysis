# 1축: 팀 전체 데이터셋·연구모델·CME 대시보드 재감사 (2026-10-15)

**범위:** GitHub의 8개 브랜치, 각 브랜치 연구·모델·데이터셋, CME 모의투자 통합 Next.js 대시보드, Gold 뉴스 터미널, Silver 뉴스 알림 서비스. 원격 파일/코드/이전 검증 보고서의 정적 감사이며 실제 API·PC 데이터 캐시나 라이브 실행을 검증한 것은 아니다.

**원칙:** 분석과 연결 계획만 작성. 기존 NASDAQ100 및 팀원 브랜치·동결 연구 산출물 변경 금지. 2026-10-19 이전 대회 DEMO 계좌 주문/취소/포지션 변경 요청 금지. 실계좌 주문 영구 금지.

## 1. UI와 실제 분석 실행 경계

| 프로젝트 | 본래 UI | 관련 분석/데이터 | 목적 |
|---|---|---|---|
| main / feature/dashboard-explicit-regime-recording | Streamlit, dashboard/app.py | FRED/ALFRED/Cboe/EODHD MOVE/ISM/Yahoo; 31 원천·93 특징·frozen 4국면 | 공통 매크로 기준/운영 레짐, 빈티지 기록 |
| gold | 별도 macro-terminal/ Next.js | Telegram WalterBloomberg·FinancialJuice 두 채널, 규칙 중요도/자산 분류, 중복제거, 지속성/알림. **가격 sidebar는 MOCK.** | 실시간 뉴스와 중요 사건 탐지, 출처 시각 |
| NASDAQ100 | terminal/ Next.js CME 모의투자 대시보드 | NQ 1~4, Part 6A/B/C 5개 자산 통합 예측, Part 7 연구 전략, FastAPI/차트/캘린더/매크로 | **다섯 자산의 최종 통합 분석 대시보드** |
| competition-mnq-2026 | 동일 terminal/에 /trading 추가 | 전략 선택, FakeBroker 및 ProgramGarden 이식·모니터 | 대회용 가상 주문 검증/미래 운영 |
| silver | 공통 Streamlit 파생 + 별도 telegram_alerts/ | 은 가격/월물/CFTC/실질금리·달러/리스크 분석, 다섯 채널 뉴스 알림 | 상세 은 연구, 추가 시장 뉴스 소스 |
| analysis/wti-first-pass | 공통 Streamlit 파생 | EIA 수급/원유선물 커브/CFTC/DXY/실질금리 | 유가·인플레이션 위험 분석 |
| NG-Analysis | 공통 Streamlit 파생 | EIA 가스 재고·생산·LNG, NOAA 기온, 커브, CFTC/기술/시나리오 | 에너지·가스 공급충격 분석 |

GitHub 브랜치 내용은 확인되었으나 브랜치 이름만으로 실제 기여자 개인 신원은 확정할 수 없다. 별도 외부 저장소/로컬 파일은 확인 범위 밖.

## 2. 팀원별 연구 데이터셋과 분석 엔진

### 공통 매크로

- 소스: main/config/regime_baseline_v2.yaml, config/dashboard.yaml, src/dashboard/data.py, src/dashboard/model.py, dashboard/app.py.
- 데이터: FRED 금리/수익률곡선/실질금리/인플레 기대/신용·유동성, ALFRED 빈티지, Cboe VIX·VIX3M·SKEW, EODHD MOVE(권한 필요), 수동 ISM, DXY/ETF/보조 선물.
- 분석: 31 원천, 93 특징, 194개 월별 보정관측(2009-11~2025-12); PCA/K-means 네 레짐 + 성장·물가·금융긴축 경제엔진. 2026년은 새로운 운영 입력으로 추론하되 frozen 과거 표본 재훈련 금지.
- 유의사항: 신뢰도는 확률 아님. 과거 군집은 장래를 알던 과거 실시간 레짐이 아니다. 현재 MOVE 구독·ISM 수동 업데이트는 신규 레짐 산출의 외부 차단요인.

### NQ + CME 모의투자 대시보드

- 소스: analysis/nq/inputs/, analysis/nq/results/part1-4/, analysis/modeling/part6a-6c/, analysis/strategy/part7/, src/nq/, terminal/, services/api/.
- 데이터: Yahoo NQ=F 연속선물 연구가격(실제 월물 아님); FRED 국채·실질금리·VXN; CFTC Legacy/TFF; SEC 현재 NDX 구성기업/QQQ holdings proxy, 캘린더; ES/RTY·달러·원자재·채권 교차자산; 가격 기술적 자료; 실제 과거 NDX 편입이력/체결 월물·CME 옵션은 미확보.
- 기존 검정: Part 1 레짐×기간 0/20 FDR 유의, Part 2 펀더멘털 0/45, Part 3 global FDR 0, Part 4 기술적 0/45. 과거 별도 일변량 분석 결과를 매수/매도 확률로 전환하면 안 됨.
- 별도 다변량 OOS: Part 6B NQ CORE_RETAINED = NQ_DFII10, NQ_DGS10, NQ_T10Y2Y; CONDITIONAL_RETAINED = NQ_DGS2, NQ_DGS5. 이는 해당 목표기간의 조건부 증분 성과이지 1m/5m MNQ 신호의 검증은 아님.
- Part 6C: nq_model_v1 4 predictive components/10 benchmark fallback; selected continuous 5D/10D/ME0 Elastic Net CORE_ONLY, ME0 direction Logistic L2. Frozen forecast as-of 2026-09-18.
- Part 7: NQ LONG_BIAS는 당시 연구 편향; 실제 실행 blocker는 DATA_STALE, REFERENCE_PRICE_PROVIDER_REQUIRED, CONTRACT_SPEC_REQUIRED, ACCOUNT_EQUITY_REQUIRED. 거래 승인/손절가격으로 해석 금지.

### Gold (gold 브랜치)

- 원본: src/analysis/gold_macro.py, config/gold_macro_v1.yaml, analysis/results/gold/, docs/gold_macro_analysis.md.
- 데이터: GC=F 연속선물, DFII10 실질금리, DXY, frozen 레짐, 롤 의심일.
- 분석: frozen 레짐에 따른 3/5/10거래일 가격 분포; Gold vs 동시기간 실질금리·달러 HAC 회귀; 과거 요인으로 조건부 미래 Gold 수익률 2×2; 롤 민감도. 독립 Gold 터미널에 2채널 Telegram 속보 파이프라인.
- 유의사항: 동시기간 상관은 NQ의 인과/미래 예측이 아님; GC 연구가격은 CME 월물 정산/거래가격이 아니고, Gold 터미널 market.ts는 의도적인 Mock.

### Silver (silver 브랜치)

- 원본: src/analysis/silver.py, silver_research.py, silver_report.py; analysis/results/silver_first_pass/ + silver_research/; snapshots/silver_research_2026-10-01; telegram_alerts/.
- 데이터: SI=F 연속선물 vs SIU26/SIV26/SIZ26 실제 월물 스냅샷; DXY·실질금리·HY OAS·CFTC 은 포지션; 은 선물곡선/계절성/기술·피보나치/지지저항; 조건부 trade/risk 검토 파일.
- 분석: 레짐별 3/5/10D 수익분포, 3000회 episode bootstrap, 동일기간 달러/금리/신용 상관, 롤 위험, current state와 계절성/포지션. 연구 스냅샷의 수익 계획을 NQ 또는 MNQ 주문으로 전용 금지.
- 강한 주의: 고물가 성장둔화의 은 상승 사례는 레짐이 단일 연속기간이고 2025년 결과 비중이 커서 일반화 불가.
- 별도 Telegram 수신: 5채널 financialjuice, marketfeed, WalterBloomberg, TheKobeissiLetter, investinglivenews. 수신·태깅·중복제거·Bot 발송·Docker/Railway 및 웹 미리보기 fallback. Gold 2채널 엔진과 구조가 겹침.
- **버전 갭:** 통합 provenance에 남은 silver SHA는 34a58b5..., 실제 silver 현재 HEAD 0efa7cc...는 그 뒤로 **7개 커밋, 뉴스 시스템 17개 파일 수정**. 원래 통합 기록은 최신 Silver 구현 기준이 아님.

### WTI (analysis/wti-first-pass 브랜치)

- 원본: src/analysis/wti.py, config/wti_analysis_v1.yaml, analysis/results/wti_first_pass/, docs/wti_first_pass.md.
- 데이터: CL=F 연속선물, EIA 원유·쿠싱·휘발유·정제유·SPR·생산·정제가동률, 저장된 역사 M1–M4 EIA 커브(~2024-04-05), CFTC Managed Money, DXY·실질금리·HY OAS.
- 분석: 194 월말의 3/5/10D 레짐 조건 수익률, EIA 직전 5년 같은 ISO주 계절 재고, CFTC 발표시점 포지셔닝, 금리/달러/신용 상관, 롤 민감도.
- 주의: 2026-09-29 고정 실행은 현재 수급 상태가 아님; EIA 기준일 ≠ 실제 발표일, 재고 주간변화 ≠ 컨센서스 서프라이즈. 당시 기존 PC 절대경로로 수집된 파일 provenance 있어 portability 점검.

### NG (NG-Analysis 브랜치)

- 원본: src/analysis/ng_macro.py, ng_fundamentals.py, ng_strategy.py, scripts/build_ng_*.py; analysis/results/ng/part1-3/.
- 데이터: EIA Lower48 재고·건성 가스생산·LNG수출, NOAA 월간 CONUS 실측 기온으로 만든 HDD/CDD proxy, CFTC, EIA NG 선물 C1-C4 커브(역사 종료 2024-04-05), NG 차트/기술/계절성/시나리오.
- 분석: 매크로 요인, 가스 수급·날씨·커브의 5D/10D/20D 수익 관계, FDR 및 롤/상호작용 강건성, 기술적 지지저항·ATR·조건부 trade/risk. 연구에서는 불확실성을 표기.
- 주의: HDD/CDD는 population-weighted forecast vintage가 아니라 area-weighted realized proxy; NG conditional trade_plan 및 미완성 options 샘플을 확정 예측/실행신호로 전환하지 말 것.

## 3. **실제 소스 포함 여부** — 통합 오류의 본질

competition-mnq-2026 원격 Git 트리를 확인한 결과:

| 소스 폴더/패키지 | 실제 present? | 의미 |
|---|---|---|
| analysis/nq/results/part1-4 | YES (97 추적 파일) | NQ 원래 연구 저장됨 |
| analysis/modeling/part6b | YES (24 추적 파일) | 5자산 OOS 모델링 기록 있음 |
| analysis/modeling/part6c | YES (11 추적 파일) | 5자산 frozen forecast 패키지 있음 |
| analysis/strategy/part7 | YES (10 추적 파일) | 5자산 frozen 전략·위험 연구 패키지 있음 |
| analysis/results/gold | **NO** | Gold 개인 실증 원본 재사용/재실행 불가 |
| analysis/results/silver_research + silver_first_pass | **NO** | Silver 상세 데이터/표/코드 미포팅 |
| analysis/results/wti_first_pass | **NO** | WTI 개별 수급·CFTC 증거 미포팅 |
| analysis/results/ng | **NO** | NG 날씨·수급·연구 결과 미포팅 |
| src/analysis/gold_macro.py, silver_research.py, wti.py, ng_macro.py, ng_fundamentals.py, ng_strategy.py | **NO** | 팀원 각 분석 엔진 자체 미포팅 |
| gold:macro-terminal/ | **NO** | 실제 Telegram 뉴스 수집/규칙 분석/DB/SSE 미포팅 |
| silver:telegram_alerts/ | **NO** | 5채널 속보 알림·중복 제거 미포팅 |
| terminal/ | YES (43 추적 파일) | CME 최종 Next.js 대시보드가 존재 |

기존 Part 5A/5B 통합 자료의 컴포넌트 REUSE/COMPACT_EVIDENCE_ADAPTER 판정은 **실제 원본 데이터셋과 상세 팀 모델이 프로그램 내부로 들어왔다는 증거가 아니다.** 구체적으로 services/api/assets.py는 다섯 자산의 팀 결과를 주로 source_branch/source_commit 및 요약 텍스트로 제공한다. 공통 Part 6C 모델은 별도의 frozen 예측 패키지이며, Silver/WTI/NG 최신 브랜치 데이터와 분석 코드를 전량 가져온 것과 같지 않다.

## 4. CME 대시보드 현행 실체

- terminal/config/navigation.ts: 매크로 레짐(/), 상품 분석(/assets), 이벤트 캘린더(/calendar), MNQ 모의 자동매매 관제(/trading).
- terminal/components/asset-workspace.tsx: 금리/매크로, 펀더멘털, 기술적, 커브, CFTC, 옵션, 크로스에셋, 사건, 전략/거래위험, 월별 전망 등. **UI 탭이 존재하더라도 라이브 데이터가 있다는 보장이 아님.**
- services/api/assets.py: FRED 런타임, SEC 현재 NDX proxy, EIA/CFTC, Yahoo 연속 선물 기술분석, Binance TradFi proxy, 독립된 Part 6C/7 frozen 패키지. 팀 연구의 경우 과거 요약 및 provenance만 반환; CME 실제 커브/옵션 등은 PROVIDER_REQUIRED.
- Yahoo NQ=F/GC=F 등의 연속선물, Binance QQQUSDT proxy, CME 실제 MNQ 계약 시세는 서로 구분해야 한다. NQ 거시·장중 **분석 대상**, MNQ **실제 대회 모의 주문 대상**을 UI/API에서 별도 identity로 관리.
- 뉴스: gold/silver 실제 ingestion 디렉터리 부재. 동결 속보 점수의 importance/confidence는 검증된 NQ 상승/하락 확률이 아니므로 주문 신호 금지.

## 5. 우선 보강 과제 (2축 전략 개발과 별개)

**P0: 팀 원본 lineage 복구.** Gold/Silver/WTI/NG 데이터를 최신 원본 브랜치에 pin하고 원본 CSV/JSON/코드 체크섬, 기간/단위/수정발표일/롤/라이선스 상태를 정리. 원본 브랜치 그대로 보존. 해당 모델/자료의 재사용 방식은 버전 스냅샷, read-only adapter 또는 분리 연구서비스 중 재현 검증으로 결정.

**P0: 읽기 전용 팀 증거 API.** CME /assets의 historical_evidence는 축약 텍스트만 표시하는 대신 실제 근거 분포, 시계열, 계절성, 포지셔닝, 롤 민감도, 유의성·오류·결측까지 조회 가능하도록 보강. 기존 Part 6/7 frozen을 수정하지 말고 read-only 새로운 계층으로 추가.

**P0: 데이터 시간/원천 신뢰성.** Macro FRED/ALFRED·팀 CSV·CME price·뉴스마다 observed_at, released_at, available_at, retrieved_at, freshness, source_role, selected_contract 등의 타입/시점을 구분. 모르면 null. Fixed 레짐·과거 forecast·현재 운영 heuristics 및 stale/retained를 구분.

**P0: 뉴스 두 시스템 중복/권한 관리.** Gold 2채널과 Silver 5채널의 수신/중복/알림/출처/지연 측정 기능을 비교한 뒤 하나의 canonical news_event 포맷으로 병합. 동시에 두 발신기를 띄우지 않으며 텔레그램 개인 인증 session을 저장소로 옮기지 않음. 뉴스/경제 이벤트는 NQ 위험 경보로만 사용, 미검증 방향 매핑 금지.

**P0: 이벤트 미확정 오판 방지.** src/part7/event_gate.py는 미완전 일정에 event_blocked=false와 DO_NOT_ASSUME_NO_EVENT를 동시에 담는다. downstream에서 boolean만으로 PASS 판정하지 않도록 PASS/BLOCK/UNKNOWN/INCOMPLETE를 명확히 구분하고 누락 시 차단.

**P1: 실제 NQ 분석 보강.** Part6B 실질금리/2y10y/국채 10년 핵심 변수의 시점 무결성부터 확인, 금·은·유가·NG 팀 요인을 넣은 경우와 제외한 경우의 genuine PIT/out-of-sample 비교. 설명력 증가는 자동매매 edge의 증거가 아님. 모델에 추가하지 않을 변수는 뉴스/위험 대시보드에만 제공.

**P1: 차트·UI 검증.** 분석 자료를 화면에 표시할 때 원본 branch/버전/대상 날짜/역사 vs 현재/시계열/이용 가능한 시각과 제한을 함께 보여준다. API/UI 통합 테스트와 synthetic/stale/missing-provider 테스트. 대회 계좌 주문 관련 엔드포인트는 이 축 범위 밖.

## 6. 본 감사가 확인하지 않은 사항

- 실제 2026-10-15 동시 시세/뉴스/외부 경제 API가 실행 중이거나 최신이라는 사실 (git tracked 스냅샷은 증거 불충분).
- Gold/Silver/WTI/NG 모든 원본 대형 CSV의 값 전량 또는 모델 재계산 재현 성공. 별도 클라우드 실행 환경 필요.
- 각 팀원의 로컬 미업로드 자료 또는 다른 개인 GitHub 저장소.
- 실제 수익성, CME 실시간 시세 권한 또는 모의 주문 가능 여부.
- 실제 코드 변경/이식 완료. 본 작업은 **읽기 전용 감사**이며 후속 개발을 위한 사실 확인이다.

## 주요 근거

- analysis/integration/PART5A_MULTI_BRANCH_DASHBOARD_AUDIT.md 및 part5a/{team_portability_audit,reuse_plan,branch_inventory}.csv
- analysis/integration/part5b2/{integration_provenance,historical_evidence_registry,asset_component_matrix}.csv
- config/regime_baseline_v2.yaml; docs/local_dashboard.md; docs/part8_final_dashboard.md
- analysis/nq/results/part1-4; analysis/modeling/part6b/feature_decisions.csv; part6c/final_model_registry.csv; analysis/strategy/part7/current_strategy_snapshot.json
- services/api/assets.py; terminal/config/navigation.ts; terminal/components/asset-workspace.tsx
- gold branch: docs/gold_macro_analysis.md; macro-terminal/{README.md,config/scoring.ts,core/analyzer.ts,core/dedup.ts,server/market.ts}
- silver branch: docs/silver_macro_report.md; analysis/results/silver_research/; telegram_alerts/README.md
- analysis/wti-first-pass branch: docs/wti_first_pass.md; analysis/results/wti_first_pass/
- NG-Analysis branch: src/analysis/{ng_macro,ng_fundamentals,ng_strategy}.py; analysis/results/ng/part1-3/
