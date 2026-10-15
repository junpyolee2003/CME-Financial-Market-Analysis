# 1축 — 실시간 수집 / 자동 분석 실행 점검 (2026-10-15)

## 결과 범위와 판정 기준

- 범위: competition-mnq-2026 원격 GitHub 소스(HEAD 확인), 보존된 연구 산출물, 대시보드 시작/스케줄러/상태 API, 실제 CME/Proxy 시세 구분, 클라우드 FakeBroker 실행 경로, 검증 테스트 소스.
- **수행한 검증:** 코드 실행 경로·스케줄과 모델 호출의 정적 추적, 테스트 케이스·기존 Work 개발 보고서 점검, GitHub 최근 commit status 조회. GitHub commit status는 빈 결과, workflow 조회는 PR-triggered 제한을 가지므로 CI 통과/실패를 새로 증명하지 않음.
- **수행할 수 없는 검증:** 사용자의 PC/실서버의 localhost에 접근하거나 개인 API 키/실제 런타임 캐시와 로그 확인, 유효한 CME 라이선스가 있는 시세 스트리밍 호출. 현재 개인 PC/클라우드 서비스가 **실행 중이라는 증거는 없다**. 종단간 라이브 합격 판정 금지.
- 주문/취소/포지션 변동, 금융계좌 로그인을 시도하지 않았다.

## 1. 프로그램 실행 시 시작되는 것

Windows 실행: run_dashboard.bat -> run_dashboard.ps1 -> scripts/launch_competition_dashboard.py. 런처는 api (uvicorn), scheduler (python -m services.runtime.scheduler), frontend (Next.js npm run start) **3개 자식 프로세스를 실행**하고 죽으면 전체 종료한다. 종료/컴퓨터 전원 OFF 후에는 별도 원격 호스팅이 없다면 자동 수집 중단.

대시보드에서 보는 /api/v1/runtime/status, /api/v1/providers, /api/v1/dashboard/data-status, /api/v1/automation/audit는 **저장된 작업 장부 또는 코드의 자동화 계약**을 읽는다. 반드시 현 시점 신규 성공 관측과 실제 실행 중 scheduler process를 확인해야 한다.

클라우드용 deploy/competition2026/compose.yaml은 network_mode: none, read-only offline input 데이터셋을 쓰는 **FakeBroker watcher** 한 서비스다. 외부 FRED/CME/뉴스/LS 연결이나 웹 대시보드와 스케줄러를 24시간 띄우는 구성이 아니다. Work에서 코드 개발 완료 ≠ 24시간 수집 서버 배포.

## 2. 구현된 자동화 표 (스케줄러 살아있다는 조건)

| 작업 | 주기 | 실제 수행 코드 | 판정 | 제한 |
|---|---|---|---|---|
| market | 900초 / 15분 | UpdateManager.update_market -> YahooMarketContextAdapter.fetch | 구현 | NQ=F 등 provider continuous **일봉**; 실제 CME 분봉·거래가격 아님 |
| fast_market | 60초 / 1분 | update_fast_market -> Binance REST 1m klines -> 1/5/15m 기술 오버레이 | 구현 | QQQUSDT 등 TradFi proxy, 소스 실제 갱신/바 완결/시간지연 검증 필요 |
| context | 21600초 / 6시간 | Yahoo DXY 보조 일간 컨텍스트 | 구현 | 공식 DXY 실시간 값 아님 |
| fred | 21600초 / 6시간 | FREDAdapter official series | 구현 | 시리즈마다 실제 업데이트/발표 주기가 다름; FRED API 키 필요 |
| eia | 86400초 / 24시간 | EIAAdapter | 구현 | EIA API 키 필요, 수급의 관측/발표시각 별개 |
| cftc | 86400초 / 24시간 | CFTCAdapter | 구현 | 주간 공개 지연·보고 기간별 기준일 차이 |
| sec | 86400초 / 24시간 | SECCompanyFactsAdapter.refresh_proxy | 구현 | SEC_USER_AGENT, 현재 NDX/QQQ proxy cohort |
| universe | 86400초 / 24시간 | refresh_current_universe | 구현 | 대체 QQQ proxy 이용 가능; 구성종목 역사 PIT 아님 |
| weather | 86400초 / 24시간 | NOAA weekly degree days | 구현 | NG 수급 보조, 공식 예보 vintage 아님 |
| calendar | 3600초 / 1시간 | services.calendar.future.refresh_all | 구현 | 일부 공식 일정의 완전한 시간/전체 커버리지 없음 |
| regime | 86400초 / 24시간 | refresh_operational_regime -> src.dashboard.jobs.refresh -> src.dashboard.model.run_model | 자동 갱신 경로 존재 | 31 원천 재수집 및 frozen 보정표본 재현이 성공해야 현재 운영 결과 신규 생성; MOVE/ISM 등 실패 시 LAST_GOOD 또는 fallback |

갱신 주기는 **데이터 공급자의 새로운 관측 생성주기나 CME 틱 지연을 보장하지 않는다**.

## 3. 실행되는 분석 vs 실행되지 않는 연구 예측

**자동 운영 분석**
- 운영 Macro regime: services/runtime/regime.py 의 refresh_operational_regime -> src/dashboard/jobs.py (prepare_baseline, refresh_sources, refresh_vintages, run_model) : 운영 보정 표본 불변 검증 후 최신 시점 산출. 하루 한 번 스케줄됨. 필수 누락 시 stale last-good 또는 단순 heuristic 방향성 투표.
- 단기 proxy 오버레이: services/runtime/fast_market.py : REST 1m proxy -> 1/5/15m momentum, volume, volatility; 60초 스케줄.
- Yahoo EOD 기술 분석: services/integration/technical.py의 technical_state 는 정상 저장된 자동 일봉을 기반으로 요청 시 RSI/MACD/ATR/MA 계산. 주기적 모델 fitting 태스크와는 다름.
- 크로스에셋/ordinal scenario: services/integration/live_analysis.py, 자산 상태 API 조회 시 새로 계산하며 기존 운영 캐시를 읽음. 별도 시간 트리거/학습 프로세스는 아니다.

**자동 예측 실행이 아님**
- Part 6B OOS 및 6C forecast: services/integration/frozen.py는 검증 해시를 가진 저장 JSON/CSV를 그대로 읽는다. 새로운 경제지표/틱을 입력받아 prediction 재산출하지 않는다. /api/v1/models 의 model_fitting_performed=false.
- Part 7 전략: 같은 frozen 계약, live refresh가 자동으로 매매 방향/가격/계약수 재산출하지 않음.
- MNQ AI 연구: scripts/run_mnq_research.py 는 CLI 실행 시에만 후보 연구·분석 보고서를 저장. 스케줄러가 자동 재실행하지 않음.
- MNQ 가상 실행: services/trading/runner.py 는 별도 프로세스 --watch 로 **별도 입력 JSON 파일을 10초마다 다시 읽으며 rule generate_signal + FakeBroker replay**. 자동 시장소스 연결이나 최신 선택 ML 모델을 매 봉 학습/자동 승인/운영하는 시스템이 아님.
- 팀원 뉴스: gold/macro-terminal, silver/telegram_alerts 디렉터리가 competition 브랜치에 없음. 현재 CME 대시보드에서 두 Telegram 수집기가 자동 기동하지 않는다.

## 4. 실제 NQ/MNQ 실시간 시세

- services/runtime/market_data.py: Binance Futures TradFi **QQQUSDT** proxy는 REST와 websocket 경로가 있음. terminal/components/live-market-chart.tsx는 사용자가 해당 페이지에서 proxy 차트를 열 때 WebSocket 연결·재연결한다. 서버에서 CME NQ/MNQ 시세를 24시간 지속 구독해서 모델에 흘리는 구조가 아니다.
- Massive Futures는 별도 API 키가 있어야 하며 반환 데이터는 declared delay 기본 28800초(8시간), realtime_claim=false. 특정 CME 계열 계약 history로 분류.
- /api/v1/live/{asset}/{contract}/bars 는 runtime store의 이미 작성된 CME 계약 봉만 조회하며, 데이터가 없으면 PROVIDER_REQUIRED를 반환한다. 실제 CME 계약 지속 수신/정확한 현재 체결시세 서비스가 자동 기동하는 코드는 확인되지 않는다.
- 실제 LS 데모 WebSocket probe 및 계좌 조회는 본 대시보드 스케줄러 실행 경로에 통합되어 있지 않다. 증권사 주문 프로브도 이번 감사에서 실행하지 않았다.

## 5. 발견된 상태 판정 오인 위험 — 우선 수정 P0

### A. 빈/알 수 없는 작업 결과를 SUCCESS로 잘못 처리 가능
services/runtime/automation_status.py::record_job_result 는 실패/보존 상태가 아니라면 무조건 SUCCESS를 설정한다. 결과가 빈 리스트/빈 사전이거나 인식되지 않는 status뿐이어도 성공으로 기록할 수 있다. **실제 새 관측이 없는데 최신 성공 시각이 찍힐 수 있다.** 결과 최소 건수/상태/관측일/유효 스키마를 확인해 SUCCESS 처리할 것.

### B. 1/11 작업 성공만으로 전체 OPERATIONAL
services/api/health.py::runtime_status_payload 는 한 작업 이상 SUCCESS/PARTIAL_SUCCESS/DEGRADED_RETAINED_LAST_GOOD 면 전체 status=OPERATIONAL 로 반환한다. 10개 스케줄러 작업이 실패하거나 마지막 데이터가 오래됐어도 상단 상태만 보면 정상이라고 오인할 수 있다. **핵심 필수 데이터별 신선도·의존성·스케줄러 heartbeat**를 통과시킬 것.

### C. 최신성 검사가 마지막 수집시각에 치우침
services/runtime/automation_status.py::canonical_automation_status 는 job last_successful_update와 cadence를 기준으로 신선도를 판단하며 실제 각 source_timestamp/발표시각을 요구하지 않는다. 서비스가 같은 오래된 관측을 성공적으로 또 받아도 CURRENT_SCHEDULED 표시 가능. 데이터셋 수준의 observation_at/published_at/available_at과 완료봉 검증 필요.

### D. 오래된 proxy 방향을 현재 NQ 시나리오에 재사용할 가능성
services/runtime/fast_market.py::compute_fast_market_overlay 는 upstream source timestamp의 시간차 검증 없이 freshness_status=CURRENT_SCHEDULED_PROXY 기록. services/integration/live_analysis.py::scenario_context 는 저장된 fast_market 기록을 읽고 최신성 검사 없이 fast 방향을 context factors에 넣어 ordinal 점수에 반영한다. **source_timestamp가 뒤처지거나 연결이 끊어진 경우 UNKNOWN/STALE로 처리하고 점수 제외**.

### E. fallback 방향성 투표에서 최신 관측 검사 부족
services/integration/live_analysis.py::_direction 는 FRED 계열의 마지막 두 값만 읽고 observation release/freshness를 보지 않는다. fallback은 현재시각으로 effective_date와 'CURRENT_SCHEDULED' 상태를 찍을 수 있다. 공급자 중단·빈티지/공표시점 문제에서 과거 자료를 현재처럼 보일 위험.

### F. 모델 실제 운영 vs 코드 구현 표시 차이
services/integration/automation.py::automation_audit 의 core_runtime_automation_completed=true 는 정적 구현 플래그이고 현재 소스 연동 완료/지속 운영/Part6 predictions 최신화를 증명하지 않는다. API와 UI에서 "코드 구현"·"서비스 프로세스 생존"·"최근 신뢰 가능 데이터"·"모델 성공적으로 재산출"을 **각각 별도** 표시.

### G. UI SSE는 신규 시세 이벤트 스트림이 아님
services/api/app.py 의 /api/v1/events/stream 은 30초마다 refetch 메시지를 송신한다. 개별 provider update 발생 때 push 하는 알림이나 CME market tape가 아니므로 실시간 데이터 도착 증거가 아니다.

## 6. 실제 운영 검증을 위한 안전한 읽기 전용 체크리스트

**PC 또는 원격 서버에서 전체 대시보드를 실행 중인 경우에만**:
1. 브라우저에서 http://127.0.0.1:8000/api/v1/runtime/status 접속. 11개 job별 last_attempt / last_successful_update / latest_status / freshness 확인.
2. http://127.0.0.1:8000/api/v1/providers 에서 각 provider의 현재 수집 기록, 실제 소스 관측일/신선도를 확인.
3. http://127.0.0.1:8000/api/v1/automation/audit 및 /api/v1/dashboard/data-status : 구현 분류 vs 실제 successful provider count를 혼동하지 않기.
4. http://127.0.0.1:8000/api/v1/macro/operational-regime 에서 source_mode, refresh_status, effective_date, current_input_blockers, freshness_status 확인. 운영 레짐이 새로 산출된 것인지 stale retained/heuristic인지 비교.
5. http://127.0.0.1:8000/api/v1/assets/NQ/forecast 와 /api/v1/models에서 forecast_as_of 및 model_fitting_performed=false 확인; 신규 5D/10D 예측이 수집과 연동되지 않는 것이 설계상 현 상태.
6. http://127.0.0.1:8000/api/v1/market-data/NQ/sources 에서 proxy vs delayed CME history vs Yahoo를 분리.
7. 원래 팀 브랜치 소스는 배포된 것이 아니므로 뉴스 수신/연구모델 재계산은 별도 독립 서비스에서 실제 실행 증거 필요.
8. data/runtime/terminal/{scheduler.log,api.log,frontend.log} 및 data/runtime/providers/health/JOB_*.json, data/update_cache/ 내 run manifests 확인. 절대로 .env/API 키, 세션, 계좌정보를 공개 채팅이나 Git에 붙이지 않는다.
9. 장기 운용 확인: 2회 이상 스케줄 주기의 간격으로 시각 증가/관측일 갱신을 검증하고, 의도적 네트워크 실패/프로세스 종료 모의 테스트에서 마지막 정상값 보존 및 STALE 표시를 검증.
10. 본 검사는 **읽기 전용**. 실제 계좌·모의계좌 주문 API를 호출하지 않는다.

## 7. 합격 기준 및 현황

| 요구사항 | 현재 |
|---|---|
| 런처가 스케줄러를 띄움 | 코드상 충족 |
| 11개 작업 주기 | 코드상 충족, 실제 데이터 성공/오류 미확인 |
| 실시간 NQ/MNQ 계약가격의 모델 입력 | 미구현/권한 미확인 |
| 매크로 운영 레짐 새 수집 기준 정시 재산출 | 호출 경로 구현, 실제 최근 성공 미확인 |
| SEC·매크로·경제일정 신뢰 가능한 보조 분석 | 일부 API 구현, 발표/빈티지/원천 신선도 등 검증 필요 |
| 다섯 상품 Part6B/C 새 피처로 자동 forecast 실행 | 미구현(의도적 frozen 조회) |
| 팀원 Gold/Silver 뉴스 자동 수집·분석 통합 | 미통합 |
| 장시간 클라우드 상시 자동 수집 | 미배포/미검증; 현재 Docker는 네트워크 없음 |
| 총체적으로 실시간 수집→NQ 분석→검증된 모델 갱신 | **불합격 / 연결 미완** |

### 소스 직접 확인

- scripts/launch_competition_dashboard.py
- services/runtime/{scheduler,automation_status,update_manager,market,market_data,fast_market,regime}.py
- src/dashboard/{jobs,data,model}.py
- services/api/{app,health,providers,assets,macro}.py
- services/integration/{automation,technical,live_analysis,frozen}.py
- terminal/components/{live-market-chart,macro-workspace,asset-workspace,status-workspace}.tsx
- scripts/run_mnq_research.py; services/trading/{runner,monitor,selection,research}.py
- deploy/competition2026/{Dockerfile,compose.yaml}; docs/competition2026/{CLOUD_RUNBOOK,IMPLEMENTATION_REPORT}.md
- tests/{test_full_auto_runtime,test_realtime_market_data,test_part8_1_stabilization}.py

**실질 판정:** 구현된 자동화 스케줄러/부분 실시간 proxy 분석은 있지만 **CME 실시간 계약데이터 자동 ingest와 새 Part6C AI 모델의 주기/이벤트 기반 prediction, 팀원 뉴스 모델 전체 자동화는 아직 없다.** 사용자의 PC·외부 서버에 접근하지 못해 지금 실제 자동 실행 중이라고 확정할 수는 없다.
