# S0 NQ·매크로 품질 게이트 — 2026-10-17 검증 결과

## 실제 소스 상태 (GitHub 원장 기준)

- `docs/competition2026/r1_sources.json`: `verified_nq_minute_rows=0`, `actual_live_rows=0`. 외부 NQ 소스 구독·다운로드·원본 수신은 **이번 작업에서 수행하지 않음**. Yahoo 6,565 NQ 보조 일봉을 CME 검증된 NQ 분봉으로 오인 금지.
- `services/trading/bplus/quant/core_ml/nq_import.py`: 원본 CSV SHA, 월물, 계약 연쇄, 1분봉 시각/가격, 최초 수신/이용가능 시각의 형식상 QA. 원천 manifest는 공급자가 작성할 수 있으므로 독립 라이선스/완전성 인증은 **미완료**.
- `services/trading/bplus/quant/r1/sessions.py`: 제공된 세션 기준 완성 일봉/주봉 생성, 정책에 없는 월물 변경 거부. 새 수정은 중복 roll 정의 및 관측되지 않은 roll 정의도 차단. **거래소 운영 캘린더/특별세션 원문 독립 대조는 미완료**.
- `services/trading/bplus/quant/core_ml/nq_import.py::paired_asof`: NQ/MNQ 1분 가격 비교 때 관측시각 ≤ 수신시각 ≤ 가용시각 ≤ 판단시각, 동일 만기·비보정 실제 월물 검사. `order_price_mapping_approved=false` 불변.
- `services/runtime/reduced_macro.py`: 현재 FRED 관측에 기반한 **설명형** 레짐. ALFRED 시점별 vintage·실제 수신 로그와 다름. `forecast_probability=null`, `execution_permitted=false`.
- `services/trading/bplus/quant/core_ml/integration.py`: ML/strategy shadow는 별도 RESEARCH_ONLY, `signal_valid=false`, 통과 가능한 주문 경로 없음. 실제 시장 macro/NQ PIT feed가 0이므로 integrated-market-data PASS를 주장할 수 없음.

## 최종 S0 수용에 필요한 증거

1. **진짜 NQ 연속 계약 원천** — 계약별 NQ 분봉 CSV + licence/issuer + 실제 레코드 hash + roll policy + 교차 월물 호가. 허가된 현재 데이터 원천이 있으면 원본 수집 증거를 보존해 입력.
2. **롤·세션** — 실제 거래소 달력/정규 및 특별 폐장·DST·완성봉·연속 월물 명세를 외부 근거와 대조하고 음성 테스트.
3. **거시 PIT** — 매크로 발표 당일 컨센서스, published/first_received/available/corrected 시각, 초기 vintage + 개정 기록. FRED 현재 최신값을 과거 초기값처럼 대입 불가.
4. **모델 입력 일치** — stage1/macro/NQ/news 각각의 해시·시간·instrument role을 동일 결정시각에 모델 snapshot과 결합하고 데이터 누락/지연/수정 시 반드시 fail closed.

S0 소스 적합성은 위 네 가지 실물 증거로만 100% 승인. 코드 회귀/CI 성공만으로 `S0=100%` 표시 금지. Stage 시작 기준 70% 유지, S1→S5 순서로 임의 전환 금지.

## 안전·불변

코드 개발 브랜치 `axis-s0-s5-evidence-hardening-20261017`, Draft PR #4. 원본 R1/W1/W2/W3 receipt·Gold 브랜치/실계좌/모의계좌 미변경. 계좌/주문/API 인증 없음. G-INT3 BLOCKED, `execution_permitted=false`, 승인 전략0, 새 독립 OOS0.
