# 1축 — 기존 팀 대시보드 데이터·분석 틀 1차 정적 감사

- 감사일: 2026-10-15 (KST)
- 범위: 원격 GitHub 코드·설정·과거 감사/연구 산출물. **로컬 PC의 최신 캐시나 실제 API 최신값은 확인하지 않음.**
- 감사 대상: `main` Streamlit 매크로 대시보드, `feature/dashboard-explicit-regime-recording` 명시적 레짐 기록, `gold` 독립 Next.js 뉴스 매크로 터미널, `NASDAQ100` NQ 연구·통합 Next.js 터미널, `competition-mnq-2026` 최신 파생 브랜치.
- 브랜치별 코드 출처는 확인했으나 **누가 어느 브랜치를 작성했는지의 저자/소유권은 GitHub 브랜치 이름만으로 확정하지 않음.** 다른 개인 저장소에 만든 팀원 대시보드가 있다면 이 감사 밖임.
- 감사 방식: 파일과 구조, provenance, 연구 결과 요약, 모델 검증 문서, 실행 스케줄러·프런트엔드 데이터 연결 검사. GitHub의 정적 기록은 실제 실행 중 서비스 상태를 증명하지 않는다.
- 이번 작업은 분석 감사만 수행. 연구 baseline·코드·매매 실행 설정 변경 없음.

## A. 대시보드·분석 계층 비교

| 출처 | 기술·실제 범위 | 주요 자료 | 분석 틀 | 재사용 | 핵심 제한 |
|---|---|---|---|---|---|
| `main/dashboard/app.py` | Streamlit 시장/매크로 로컬 모니터 | FRED, ALFRED 빈티지, Cboe, Yahoo, EODHD MOVE, 수동 ISM | 31원천→93특징→11차원 PCA/K-means 4국면 + 성장/물가/금융긴축 경제 엔진; frozen 194개월 | 레짐 수학, 데이터 PIT, 단위·중립적 설명, 실패시 이전값 보존 | 실시간 NQ 매매 신호 아님. 모델에는 MOVE entitlement와 최신 ISM 값 문제가 남음. 신뢰도는 확률 아님 |
| `gold/macro-terminal` | 별도 Next.js·Telegram 뉴스 인텔리전스 | WalterBloomberg, FinancialJuice 메시지 | 정규식 사건 분류, 규칙 중요도/자산별 방향성, 다중 출처 병합, 45분 중복 제거, 이벤트·알림 처리 | **뉴스 수집·중복/출처·발행/수신시각·안정적인 메시지 파이프라인**을 NQ 이벤트 레이어에 재사용 가능 | 시장 가격 API는 Mock. 뉴스 importance/confidence는 예측확률 아님. Telegram 인증/저작권/약관 점검 필요 |
| `NASDAQ100` | 기존 NQ 리서치 + Python FastAPI + Next.js 통합 분석 터미널 | Yahoo NQ=F, FRED/CFTC/SEC/EIA, Nasdaq/QQQ 구성종목, 시장 Proxy, 공식 캘린더 | Part 1–4 실증연구, Part 6B/C forecast, Part 7 위험·전략 연구, 기술/크로스에셋/시나리오 | NQ 분석 중심 프레임워크; 레짐·리스크 컨텍스트 | Yahoo 연속선물/바이낸스 프록시는 CME 실제 계약가격이 아님. 5D/10D 연구를 5m 예측으로 읽을 수 없음 |
| `competition-mnq-2026` | 대회용 연구/가상매매/모니터 | 상위 자산 재사용, FakeBroker·데이터 파이프라인 | 전략 후보 연구·실행 계층 | 보조 검증/연결 계약 | 실제 MNQ 충분한 데이터/OOS/LS 주문 검증 미완 |

기존 Part 5A 감사가 이미 7개 branch의 재사용 후보를 검토하여 mock 가격 차단과 frozen 분리를 규정했다. `gold` 뉴스 터미널은 여전히 `gold/macro-terminal/*`에 독립적으로 존재하며 **현행 `competition-mnq-2026/terminal`에는 그 Telegram/뉴스 ingestion 파이프라인 자체가 들어있지 않다**(파일 트리·API 확인).

## B. 수집 데이터 감사

| 변수·가족 | 현재 출처·유형 | 갱신 정책/과거 근거 | 1축 평가 | 필요한 개선 |
|---|---|---|---|---|
| 성장·물가·정책금리·국채 2/10년·실질금리 | FRED official macro, ALFRED historical vintages | 런타임 FRED 6시간 확인; 월/주/일 발표의 실제 주기 다름 | **유지**. 관측시각 vs 최초 공표시각 vs 수집시각 구분이 큰 장점 | 발표 시각(동부시간), vintage/revision 저장, surprise 컨센서스 공식 출처 없으면 null |
| 통합 매크로 레짐 | 2009-11~2025-12 frozen 31원천·93특징·194개월; 운영 확장 | 최신 운영 갱신 또는 retained/heuristic | **유지하되 운용 유효성 심사** | MOVE 구독, ISM 수동 입력 해소, stale/retained/fallback 상태마다 명확한 사용자 노출 및 실행 제외 |
| 금리·스프레드 해석 | FRED 10Y-2Y, DFII10, T10YIE, HY OAS | %p/bp, 관측일 검증 | 유지 | 금리 수준·변화·예상 대비 surprise를 구분; FRED 공개 지연이 장중 이벤트 반응을 대신하지 않음 |
| VIX/VXN/SKEW/MOVE | Cboe/FRED, 일부 EODHD·동결 CSV | VIX/VXN FRED 분배, 일부 licensed/delayed/frozen | **조건부 유지** | VIX/VXN/MOVE 사용한 Risk-On/Off가 실제로 언제 갱신됐는지 명시; MOVE 의존성 제거 여부 연구 |
| Yahoo NQ=F 및 기타 연속선물 | Yahoo EOD auxiliary | 시장 문맥 15분 poll, 기초 값 자체는 보조 일봉 | **차트/연구용 유지** | 실제 거래되는 MNQ 계약 OHLC·틱·거래량·롤과 결합하지 않고 엄격히 분리 |
| Binance QQQUSDT TradFi | 바이낸스 proxy | 빠른 1m 오버레이/분 단위 분석 | **NQ 신호 입력으로 사용 전 재검토** | 거래소/종목·시간대·추적 오차·유동성/거래량 독립성을 검증. CME 체결가격 대체 금지 |
| Nasdaq-100 현재 구성기업·SEC Company Facts | Nasdaq 공식/Alpha Vantage QQQ 보조; SEC | 일별 현재 상태/일부 ticker 갱신 | **현재 펀더멘털 컨텍스트 유지** | 공식 NDX 구성 vs QQQ proxy 명확화; 과거 membership·개정/공시의 PIT 누락, survivorship bias 차단 |
| CFTC NQ 포지셔닝 | CFTC Legacy/TFF | 주간/공개 지연 | 컨텍스트 유지 | E-mini만/마이크로 미합산 문서화; 발표 전 정보 사용 금지; 순포지션 변화 신호 검증 |
| CPI·PPI·PCE·NFP·FOMC·실적 캘린더 | ALFRED, BLS/BEA/Fed/FRED 일정·일부 추적 스냅샷 | 일/시간별 수집 시도; 일부 공식 parser/시간 필드 부족 | 위험 이벤트 표시 유용 | **검증된 시간만** 사용, 미확인 시각은 null; future calendar coverage incomplete를 NO_EVENT로 해석 금지 |
| 골드 브랜치 Telegram 뉴스 | 공개 구독 Telegram 2개 채널 | 실시간 MTProto, 중복제거·source/provenance, 처리시각 기록 | 우선 통합 후보: 이벤트 감지·리스크 경보 | 소스 라이선스·지연 측정; 출처 신뢰도와 루머 확인; importance 0~100을 예측확률·수익 방향으로 사용 금지 |
| CME NQ/MNQ 실제 계약·옵션·커브 | 데이터 권한 필요한 별도 연결 | 2026-10-15 전 대회 권한 미검증 | 매매 목적 핵심 외부 의존성 | 계약별 1m/5m/호가·정산·월물/휴장·출처·지연·라이선스 확인 필요; 개막 전 계좌 주문 금지 |

**주의:** GitHub의 최신 `analysis/nq/status/latest_collection_summary.json`은 2026-10-01 기록(74개 inventory 중 BLOCKED=8/OK=8/STALE=7 요약, 나머지 상태 개수는 요약 범위에 포함 안 됨). 이 스냅샷으로 2026-10-15의 실제 데이터 가용성을 주장할 수 없다.

## C. 분석 프레임워크 정확성

1. **Frozen Macro v2:** 31 원천/93 파생 변수, PCA/K-means(4) + 경제 점수. 고정된 2009–2025 전체 표본에서 계산한 *과거 레짐*은 사후 분류이며, 과거 시간에 그 레짐을 실시간 알고 있었다는 증거가 아님. 레짐 confidence도 `top_score-second_score` 등 점수 차이이지 posterior 확률이 아님.
2. **NQ Part 1 레짐×수익률:** Yahoo NQ=F의 2009–2025 역사 상관, 4 국면×5 기간 FDR 유의 0/20. **레짐 자체를 방향 신호로 확정 불가.** 특히 과열 레짐 표본 n=12.
3. **NQ Part 2 펀더멘털:** SEC 공시 중복/개정 처리를 재감사 후 corrected, 45 primary tests FDR 유의 0. 현재 QQQ holdings로 구성된 분석 코호트는 과거 Nasdaq100 전체에 대한 불편 추정량 아님.
4. **NQ Part 3 금리·유동성·크로스에셋:** 42 primary tests(40 reliable), global FDR 유의 0. 역사적 CPI/PPI/NFP 등의 정확한 서프라이즈·공표시각 데이터 부재로 event reaction 실증은 보류. 지금 cross-asset은 **설명·위험 문맥**, 인과/예측 점수 아님.
5. **NQ Part 4 기술적·옵션:** 45 primary tests FDR 유의 0; 검증된 CME futures options chain/contract별 실측값 없음. 차트 RSI/MACD/ATR/트렌드라인은 기술적 *기술통계*이며 대회 수익 신호로 승인되지 않음.
6. **Part 6B/C 모델:** OOS 모델링을 별도 수행해 NQ의 CORE_RETAINED 3, CONDITIONAL_RETAINED 2 특징 근거를 보고. 이 결론은 Part1–4 개별 일변량 테스트가 0이라는 사실과 같은 검정이 아님; 조건/목표/가족별 기준을 함께 기록해야 함. 마지막 frozen forecast as-of=2026-09-18; 2026-10-15 현재 실시간 신호가 아니다.
7. **Part 7 전략:** NQ `LONG_BIAS`는 frozen 보고서의 5D/10D 전술 및 월말 확인 문맥. 실제 `execution_status=MULTIPLE_BLOCKERS`, `REFERENCE_PRICE_PROVIDER_REQUIRED`. **5분봉 매수 신호·실제 계약 손절가가 아님.**
8. **Operational `live_analysis.py`:** 검증된 운영 레짐이 없으면 방향성 투표 heuristic으로 대체. fallback은 모델 refit/검증과 다르고, source freshness 누락 시 불완전할 수 있음. 런타임 '현재'는 보통 polling 된 공식 관측 또는 auxiliary 데이터.
9. **Part 7 이벤트 게이트 잠재적 인터페이스 위험:** `src/part7/event_gate.py`에서 일정 미완전 시 `event_risk_status=FUTURE_EVENT_COVERAGE_INCOMPLETE`지만 `event_blocked=False`. downstream이 boolean만 보며 '안전'으로 오판할 소지. 새 `services/trading/selection.py`는 `event_gate=='PASS'`를 강제하므로 현재 가상 트레이더의 차단과는 구분되지만, 1축 공통 상태 스키마에서 **UNKNOWN/INCOMPLETE = not-ready**로 통일할 필요.
10. **Gold news:** 중요도 점수·감성/방향성·confidence는 규칙(언론 보도/키워드·중복 출처)에 의한 설명/경보. 실제 사후 NQ 수익 방향 예측 성공률을 기록한 모델이 아니므로 주문 신호/확률로 사용하면 안 됨.

## D. 분명한 통합 누락과 개선 우선순위

**P0 — 분석 출처 일관성**
- 모든 API/프런트엔드 표시/전략 스냅샷에 **source_role, observation_at, published_at/released_at, available_at, retrieved_at, last_success, age, bar_completion, selected_contract, provider_status**를 일관되게 노출. 모르는 발표시각을 임의로 채우지 않음.
- Frozen vs validated current regime vs retained stale vs heuristic fallback을 제목·API 모두에서 구분; `macro` 페이지가 60초마다 다시 조회돼도 원천 FRED가 실제로 60초마다 갱신되는 건 아님.
- `event_gate` 상태 머신을 PASS/BLOCK/UNKNOWN/INCOMPLETE로 통일하고 boolean만으로 '이벤트 없음'을 추론하지 않기.

**P1 — 팀원 자료 재사용**
- Gold 브랜치의 Telegram ingestion → source proof → normalize → dedup → rule-based NQ relevance → news event stream의 재사용 가치가 큼. **독립 pipeline을 격리한 읽기 전용 뉴스/위험 레이어**로 연결하되 mock prices·directional importance score·임의 confidence는 매매 신호로 옮기지 않음.
- 공식 경제일정·실제 경제 발표치의 timestamp/consensus/vintage와 Telegram 속보의 received/published 시각을 별도 관리. 서로 충돌하는 속보·수치를 자동 결합하지 않음.
- 다른 브랜치의 사용자·팀원 코드를 원본 브랜치 변경 없이 별도 패키지로 포팅하고 회귀검증.

**P2 — NQ 연구 보강**
- NQ 실제 계약별 날짜/시간/장중데이터(가능한 1m/5m) 확보 후 NQ와 MNQ의 움직임·괴리/세션·비용을 별도 검증.
- 기존 frozen 연구 자체는 유지. 신규 feature/version 패키지에서 매크로 지표 영향·진입 시점·도메인 전환·레짐 분류의 genuine PIT/oos를 테스트.
- 검증된 출력 예시: 단기 risk-on/off/unknown, 이벤트 창 위험, 장중 변동성/추세 환경. **유의성이 검증되지 않으면 NO_SIGNAL/UNKNOWN**으로 남김.

## E. 통합 대상·보류·차단 판정

- **즉시 재사용 가능 (설계 수준)**: FRED/ALFRED 시점 관리, 보정 표본 고정, 데이터 상태·품질 감사, 리스크/뉴스 provenance, Streamlit 한국어 설명, Next.js/FastAPI 추상화, source health.
- **조건부 재사용**: heuristic 위험판단, NQ 5D/10D macro bias, Gold news impact/direction, SEC 구성기업 proxy, Yahoo·Binance auxiliary. 각각 검증·출처 레이블 유지.
- **매매 입력으로 사용 불가**: Mock market quotes, 2026-09-18 frozen NQ 현재 전망의 실시간 전용 전용, Yahoo continuous 선물의 정확 계약 체결가격, Binance perpetual의 MNQ 거래량·실제 계약 P/L, 실측 부재한 CME 옵션 감마, FDR 0 관계의 확정적 강도 점수.

## F. 다음 1축 작업 인수 기준

1. 현행 프런트 각 카드/지표에서 원천 파일·계산 파생·갱신/마지막 성공·제약까지 trace 가능한 **lineage matrix** 작성.
2. 31 모델 입력 및 NQ 전용 지표별 샘플 기간, 빈티지/발표시각, 누락/중복/재작성 테스트. Provider 비밀키는 노출 금지.
3. Main/Gold/NASDAQ 각 분석 틀을 **descriptive / explanatory / predictive / execution-suitable** 4단계로 분류.
4. 공식 캘린더 + Gold 뉴스 이벤트의 NQ risk read-only 통합 설계. 실시간 웹 소스 접근 권한이 없으면 blocked, 실시간이라고 포장 금지.
5. 매크로 레짐 및 event gate의 stale/unknown 시 분석에 근거 없는 directional signal이 나오지 않는 회귀 테스트.
6. 개선 전후의 오탐·갱신 지연·자료 출처 커버리지·NQ 이벤트 범위 비교 리포트. 실제 계좌 주문·취소·포지션 변경 테스트는 개막 전 절대 금지.

## 주요 근거 파일

- `analysis/integration/PART5A_MULTI_BRANCH_DASHBOARD_AUDIT.md`
- `analysis/integration/part5a/branch_inventory.csv`
- `analysis/integration/part5a/reuse_plan.csv`
- `config/regime_baseline_v2.yaml`
- `docs/local_dashboard.md` (`main`)
- `gold/macro-terminal/README.md` (`gold` branch `macro-terminal/README.md`)
- `gold/macro-terminal/server/market.ts` (MockMarketDataProvider)
- `gold/macro-terminal/core/analyzer.ts`, `gold/macro-terminal/config/scoring.ts`, `gold/macro-terminal/core/dedup.ts`
- `analysis/nq/inputs/nq_data_inventory.csv`
- `analysis/nq/results/part1/part1_handoff.json`
- `analysis/nq/results/part2/pass2/part2_pass2_handoff.json`
- `analysis/nq/results/part3/pass2/part3_pass2_handoff.json`
- `analysis/nq/results/part4/pass2/part4_pass2_handoff.json`
- `analysis/modeling/PART6B_OOS_MODEL_VALIDATION.md`
- `analysis/modeling/part6c/part6c_handoff.json`
- `analysis/strategy/part7/part7_handoff.json`
- `docs/FULL_AUTO_UPDATE_AUDIT.md`
- `services/runtime/{scheduler,update_manager,regime,market,fast_market,sec,universe}.py`
- `services/integration/{live_analysis,frozen}.py`
- `src/part7/event_gate.py`
