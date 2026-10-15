# 1축 P0 — 매크로 레짐 자동화 장애 진단·상태 오판 개선 (2026-10-15)

## 작업 결론

2026-10-15 실제 사용자의 CME Next.js 대시보드 「데이터 상태」 화면에 따르면 FRED/ALFRED, Yahoo, EIA, CFTC, SEC, Nasdaq/QQQ, NOAA 및 다수 공식 일정이 수집 성공 시각을 기록한다. 따라서 전체 자동 스케줄러가 정지했다는 가설은 사실이 아니다.

다만:
- 검증 운영 Macro Regime은 **DEGRADED, 성공 기록 없음**, scheduler 측 일부 RUNNING.
- Gold/Silver Telegram 뉴스 공급자 미연결, 일부 EIA/DOL/CME 등 미래 일정 수집은 오류.
- CME 실제 MNQ 가격·옵션 권한 미연결.
- Part 6B/C/7 frozen 연구는 운영 시점 새 ML 예측 실행이 아니다.

본 패스는 기존 성공 소스를 교체하지 않고, **막힌 레짐의 실제 원천을 노출하는 안전한 진단 + 데이터 신뢰도/집계 모델 로직 고정**에 집중했다. 부재한 MOVE/ISM 자격증명·권한·최신 공식 수치를 임의 생성하지 않았으며 frozen 모델·원본 브랜치·실제 주문 계층을 손대지 않았다.

## 실제 커밋된 수정

1. **수집 false-green 방지:** services/runtime/automation_status.py
   - 빈 결과/알 수 없는 상태/공급자 이용불가 => 무조건 SUCCESS 아님.
   - calendar 일부 공급자 성공+실패 => PARTIAL_SUCCESS.
   - 레짐의 VALIDATED + auxiliary partial도 PARTIAL_SUCCESS로 보존.
2. **전체 상태 false-green 방지:** services/api/health.py
   - 11개 중 1개 성공만으로 OPERATIONAL로 표시하던 판정 수정.
   - OPERATIONAL은 모든 작업의 최근 명시적 SUCCESS + freshness 충족 때만.
   - PARTIAL_OPERATIONAL과 unhealthy_job_ids 구분.
3. **NQ 시나리오 안전:** services/integration/live_analysis.py
   - Binance TradFi 1m proxy의 source_timestamp 및 last_success 검증 후 stale 제외.
   - proxy는 core ordinal 점수가 아닌 보조 확인.
   - 매크로 간이 fallback의 FRED/일봉 값은 원천 관측일+재수집 시각 기준 검사 후 방향 투표에 사용.
4. **레짐 실패 원천 자동 진단:** services/runtime/regime_diagnostics.py, services/api/app.py
   - **GET /api/v1/runtime/regime-diagnostics**
   - 서버 로컬 저장소의 현재 진행/실패 run 폴더를 read-only 검사: 31개 모델 필수 지표 실패, 추가 보조 지표, ALFRED 빈티지, ISM 최신 기준월 부족, 마지막 성공 레짐과 실행 상태.
   - 비밀키, raw exception, 사용자 경로/환경변수/계좌정보, 개인 채팅 내용을 반환하지 않음.
   - latest.json이 아직 어제 기록일 경우, job.json의 현재 진행 중인 run_id와 폴더 우선.
5. **CME 「데이터 상태」 UI 진단 패널:** terminal/components/status-workspace.tsx
   - 새로운 「검증 매크로 레짐 · 자동 산출 장애 진단」 카드: 필수 원천·빈티지·ISM, 현재 실행 상태, 마지막 유효 레짐 기준일을 30초 polling.
   - 코드 구버전/연결 실패 시 대기 표시. "오류 없음"과 "아직 실행 기록 없음"을 혼동하지 않도록 문구 명시.
6. **새로 검증된 레짐 유실 버그 수정:** services/runtime/regime.py, services/runtime/update_manager.py
   - UI collector의 refresh() 코드 1은 **필수 31지표가 아닌 보조 지표 한 개 실패**로도 발생한다.
   - 예전 코드에서는 run_model()이 검증된 새 레짐을 정상 저장하더라도 code!=0이면 RETAINED_LAST_GOOD/STALE 취급하는 문제 발생 가능.
   - 현재 실행이 실제로 새 `last_regime`을 출판하고 검증된 `status: ok` 이면 `SUCCESS_MODEL_PARTIAL_COLLECTOR`로 사용. 수집 상태는 `PARTIAL_SUCCESS`; 모형 계산 자체는 유효.
   - 반대로 모델 검증 실패·새 last_good 없음이면 절대 SUCCESS로 승격 금지.
7. **회귀 테스트:** tests/test_full_auto_runtime.py, tests/test_axis1_regime_diagnostics.py, terminal/tests/full-auto.test.tsx. GitHub Actions .github/workflows/mnq-competition.yml가 신규 파이썬 테스트를 실행하도록 연결함.

## 아직 수행되지 않았거나 차단된 작업

- 사용자 PC의 `data/update_cache/dashboard/job.json`·최신 `runs/<run_id>/status.csv` 원자료 확인. GitHub만으로는 로컬 값 읽기 불가능.
- 최신 `MOVE`는 EODHD 권한이 필요하며, `ISM`은 기존 수동 Excel + 최신 CSV 데이터 공급 계약. 자격증명·수동값이 실제로 존재하는지 모름. 체크하기 전에 값/시간을 추정하거나 frozen 31-input 모델에서 임의 제거하면 안 됨.
- 일부 공식 캘린더는 원천별 정확한 HTTP/파서 오류 코드가 확인되기 전까지 근거 없는 공급자 교체 금지.
- CME 실제 MNQ 계약 스트림은 대회 권한/라이선스 확인 필요. Yahoo NQ=F와 Binance QQQUSDT proxy 대체 금지.
- Work는 GitHub 개발 브랜치 수정 가능하나 사용자의 **현재 실행 중인 Windows 앱은 자동 동기화되지 않는다.** 개발 코드를 로컬에 안전하게 반영하여 다시 띄운 뒤 신설 진단 섹션 확인 필요.
- 이 작업은 **실제 매크로 레짐 정상 성공을 확인했다는 뜻이 아니다**. 장애 원인 확인과 정보 왜곡 방지/운영 관측성을 만든 단계다.

## 다음 현장 점검 한 번만

1. `competition-mnq-2026` 개발 브랜치 새 코드로 로컬 앱 업데이트 및 안전 재실행(미커밋 변경이 있으면 덮어쓰지 말 것).
2. 통합 대시보드 → 「데이터 상태」 → 새 **「검증 매크로 레짐 · 자동 산출 장애 진단」** 패널 캡처 전달. 또는 `http://127.0.0.1:8000/api/v1/runtime/regime-diagnostics`의 비밀정보 없는 JSON 상태 확인.
3. 당장 새 레짐 계산 성공이 확인되면 모델 데이터 기준일/PIT/원천 지연 검증으로 이동. 실패하면 화면의 failed source IDs/ISM gap/빈티지 id에 따라 진짜 장애 수정.
4. 실계좌 접근/거래 및 2026-10-19 이전 대회 모의계좌 주문·취소·포지션 변경은 **절대 금지**.

## 수집 소스 결정

**일단 유지:** FRED/ALFRED, EIA fundamentals, CFTC, SEC, Yahoo EOD/auxiliary, NOAA, 성공한 공식 BLS/BEA/FOMC 등 일정.

**조건부 조사 후 교체/추가:** MOVE 권한/공식 지표 접근 경로, ISM 최신 발표치의 정당한 공급자, 일부 실패 일정의 공식 파서/URL, 팀원 Gold·Silver Telegram 단일 사건 레이어.

**대체 불가:** CME MNQ 월물 체결가격·호가·거래량·선물 옵션은 해당 권한 있는 CME 데이터와 일치해야 함. Binance/ETF/연속선물은 대체하지 않음.
