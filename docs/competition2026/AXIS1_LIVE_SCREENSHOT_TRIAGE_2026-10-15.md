# 1축: 로컬 운영 데이터 상태 화면 근거 판정 · 개선 결과

기준: 2026-10-15 오전 KST 사용자 대시보드 스크린샷(UTC 01:21~01:25 표시) 및 동일일 GitHub competition-mnq-2026 코드. 화면에 없는 원천 payload, 모델 에러 로그, API 자격증명은 확인하지 않았다. 실제 브로커 주문/취소/포지션 변경 없음.

## 실제 성공한 수집 vs 미검증

| 그룹 | 현장 기록 | 판정 |
|---|---|---|
| FRED/ALFRED | 10월15일 01:22Z 전후 공급자 수집 성공 | 스케줄러와 공급자 실제 동작 확인. 원본 지표의 최신 관측일은 별도 확인 |
| Yahoo market, DXY | 01:21~01:52Z 표시 | AUTO AUX 실제 동작 확인. CME 실제 월물 시세 아님 |
| Binance TradFi fast_market | 01:24Z 전후 성공, 60초 주기 | 실시간 보조 proxy 1m/5m/15m 분석 구현·실행 증거. QQQUSDT는 MNQ 아님 |
| EIA, CFTC, SEC | 공급자별 당일 수집 성공 기록, 스케줄러 일부 RUNNING | 개별 데이터 성공 증거. 동일 시점 집계 완료·전체 성공은 아직 판정 불가 |
| Nasdaq/QQQ current universe, NOAA | 당일 수집 성공 | 현재 구성·주간 기상 보조 자료 |
| 공식 경제 일정 | BLS 13, BEA 6, FOMC 20, Census 28, Fed 산업생산 15, CFTC 11, FRED 38, earnings 106, ISM 4 등 다수 검증된 미래 일정 | 일부 성공. DOL/EIA 일부/CME/calendar 공급자 오류 및 과거 EIA 일정의 최신성 문제 별도 확인 |
| 매크로 frozen-calibration 운영 레짐 | 스케줄러 RUNNING, 공급자 DEGRADED, 최근 성공 기록 없음 | **최우선 장애**. 문제 원인은 런타임 로그 없이는 단정 불가 |
| 동결 Part6C/7 | FROZEN | 구조적으로 자동 재예측/재학습 없음. 신규 분석모델은 별도 버전·OOS 필요 |
| CME 실제 선물·옵션, Telegram 뉴스 | 공급자/권한 미연결 | 자동 수집 미완 |

**중요:** 화면의 성공일자는 수집 시각이지 원천의 최근 관측 시점이나 모델 산출 시점이 아님. 11개 스케줄러 작업 전체가 완전 자동 실행되었다는 증거는 아니다. 'RUNNING'은 오류 종료와 동일하지 않으며 그 후 완료/실패를 확인해야 한다.

## GitHub 코드 패치 (개발 브랜치 한정)

1. services/runtime/automation_status.py: 빈 결과, 알 수 없는 작업 상태, 공급자 이용불가를 SUCCESS로 오인하는 문제 수정. 다수 달력 공급자의 일부 성공/일부 실패는 PARTIAL_SUCCESS.
2. services/api/health.py: 11개 중 하나만 수집되어도 OPERATIONAL로 보이던 판정 수정. 전체 jobs 상태·최근성 모두 충족할 때만 완전 정상.
3. services/integration/live_analysis.py: 180초 넘게 낡은 Binance proxy를 실시간 방향 확인에 쓰지 않음. 별도 보조 proxy를 핵심 시나리오 방향 점수에서 제외.
4. services/integration/live_analysis.py: FRED 원천 관측일과 수집 시점, Yahoo 보조 일봉의 원천시각/수집시각을 검토해 오래된 지표를 간이 매크로 방향투표에 사용하지 않도록 수정.
5. tests/test_full_auto_runtime.py: 빈 결과/일부 실패/전체 정상 판정/Proxy·매크로 stale 회귀 테스트 6개 추가.
6. GitHub Actions: 해당 패치가 포함된 CI 실행 38666532598 성공. 시험은 fixture 기반이며 실제 사설 API 제공자 최신성/작동 시각을 확인한 것은 아님.

**로컬 앱 미반영:** 위 코드는 GitHub 개발 브랜치에 저장했다. 현재 PC의 실행 중인 대시보드를 최신 코드로 pull/restart 하기 전에는 원래 동작을 유지한다. 원본 NASDAQ100 및 frozen 연구 파일은 수정하지 않았다.

## 데이터 소스 변경 결정

| 소스 | 조치 |
|---|---|
| FRED·ALFRED | 유지. 이번 현장 수집 성공 증거 있음. 레짐 vintage 발표시간 정합성과 stale만 우선 보정 |
| EIA 원천 수급 | 유지. 공급자 성공 증거 있음. 개별 energy schedule 실패와 분리하여 진단 |
| CFTC·SEC | 유지. 보고/발표일과 수집일 분리 및 PIT/유니버스 조사 |
| Yahoo 연속선물·DXY | 연구 보조로 유지, 실제 CME 계약 체결/거래량으로 승격 불가 |
| Binance QQQUSDT | 속도 우수한 보조 proxy로 유지, 실제 NQ/MNQ 실시간 시세 대체 불가 |
| BLS·BEA·FOMC·기타 정상 검증 공식 일정 | 유지. DOL/EIA 일부/CME calendar 공급자 실패 시에는 URL/HTTP/응답 스키마 진단 뒤에만 신뢰 가능 공식 소스로 교체. 확인하지 못한 시간은 UNKNOWN으로 유지 |
| MOVE·ISM | 매크로 운영 레짐의 핵심 권한/수동 입력 장애 후보. config/dashboard.yaml에서 MOVE는 EODHD entitlement 필요, ISM은 manual; data/manual/pmi_manual_updates.csv는 현재 헤더만 있음. Excel 원본 날짜 및 실제 .env 권한은 추가 검증 필요 |
| 실제 CME NQ/MNQ | 공식 대회 시작·권한 확인 후 별도 읽기 전용 quote/feed 조사. 10/19 이전 LS 모의계좌 주문 금지 |
| Gold/Silver 뉴스 | 현재 브랜치에 원본 수신기가 포함되지 않아 source/약관/중복제거/권한 확인 후 이식 필요 |

## 매크로 레짐 장애 검증 우선순위

1. data/runtime/terminal/scheduler.log 에서 regime 2026-10-15 작업의 마지막 종료 여부 및 안전한 error_type 확인.
2. data/update_cache/dashboard/job.json 및 runs/*/manifest.json 에서 31원천 수집/빈티지/레짐 단계별 blocked 목록 확인.
3. config/dashboard.yaml 의 MOVE(EODHD 구독)·ISM 수동 공급, raw/manual Excel 원본의 최종 유효 기준월 및 31개 데이터 상태 확인.
4. 보정 표본 불변 검증 실패 여부와 장시간 동작/네트워크 타임아웃 구별.
5. 누락/권한 문제를 해결하거나 **새 기준선 ID가 있는 별도 모델 실험**으로 제거 가능성을 검증하기 전에는 frozen PCA/KMeans 모델과 파라미터를 임의로 바꾸지 않음. heuristics는 확률이나 검증된 예측 모델이 아님.

## 후속 1축 우선순위

- P0: macro regime 실행 실패 정확 원인 파악 및 성공 or 명시적 차단 상태 복구. 최소 한 번의 추가 수집주기를 관찰해 recent source_timestamp와 last_successful_update 검증.
- P0: 에러가 나는 공식 일정만 실패 이유별 개선 및 last-good 유지. 미래 이벤트 UNKNOWN을 '이벤트 없음'으로 변조하지 않음.
- P1: 팀원 GC/SI/CL/NG 원본 분석/2종 뉴스 수집기를 버전 고정 read-only adapter로 연결. 기존 CME 대시보드 유지.
- P1: 실제 시계열·PIT 확실한 데이터 확보 후 새로운 운영용 NQ 모델을 별도 버전/OOS 검증으로 구축. 기존 Part6C frozen 보존.
- P2: 대회 정식 권한이 열린 이후 CME 실제 계약별 read-only 시세/지연/롤/단위 확인. 이 자체도 모의주문 허가를 의미하지 않음.

**개발 결과 검증:** GitHub CI 통과는 local provider access, 최신 원천 관측, 모델 실제 재산출, 실제 CME feed 검증과 구분. 대회 시작 전에 실제 계좌 주문 금지.
