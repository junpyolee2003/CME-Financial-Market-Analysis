# Part 8 최종 통합 구현

제품명은 **CME 모의투자 대회용 대시보드**입니다. NASDAQ100 브랜치를 `f84de286cdd2208b5f273eabe446ac22ff0ee6c0`으로 동기화한 뒤 구현했습니다. Part 6A/B/C 및 Part 7 연구 코드·설정·동결 결과와 `.gitattributes`는 변경하지 않았습니다. 연구 실행·모델 적합·2026년 결과 사용은 없습니다.

## 통합 범위

5개 자산 NQ/MNQ, GC/MGC, SI/SIL, CL/MCL, NG/MNG에 7개 전망기간, 경험적 수익률 분위수, 방향 확률 출처, 보정 진단, 변수 근거, 벤치마크 구분을 표시합니다. 전략은 연구 편향·단기 신호·중기 확인·수익률 손절/목표·실행 제한·비중첩 진단을 분리합니다. 포트폴리오의 0.5%/2%/1% 제한은 동결 거버넌스 가정입니다.

런타임은 추적된 JSON/CSV 계약만 읽고 모델 pickle과 무시된 OOS 파일을 로드하지 않습니다. `services/integration/frozen.py`가 동결 출력 해시를 검증합니다. 공통 기술적 엔진 호출은 화면용 후행 기술통계·확인된 스윙 계산이며 Part 6/7 모델 재실행이 아닙니다.

매크로는 2026-09-23 부분 월 동결 레짐을 유지하며 물가·성장·고용·금리·유동성·금융여건을 표시합니다. 5s30s는 관측일이 일치하는 DGS30−DGS5의 기술적 차이입니다. 통계는 최근 최대 252개 가용 관측의 기술통계이며 예측 변수 재선택에 사용하지 않습니다.

차트는 실제 보조 OHLC와 스칼라를 구분하고 지표·그리기·비교·비율·이벤트 마커·확인된 기술적 수준을 지원합니다. 클라이언트 지표는 고정 후행 윈도우(예: SMA/EMA 20, RSI 14 단순 평균, MACD 12/26/9, ATR 14 단순 평균, 20개 로그수익률 모집단 표준편차×√252)이며 동결 모델 입력이 아닙니다. 사용자 그리기는 시간·가격 좌표로 로컬 저장합니다. 범위 전망은 현재 계약 가격에 투영하지 않습니다.

캘린더는 8개 종류, 날짜 선택 시 전체 이벤트, 자산·중요도·검증 필터를 제공합니다. 실제 연결된 자료는 ALFRED 역사 발표입니다. 시간 주석이 명시된 경우만 원본 시간대에서 KST로 변환하며 나머지는 날짜만 표시합니다. 공식 미래 일정과 컨센서스 공급자는 미연결입니다. 정치적 방향 매핑은 null입니다.

`services/runtime/live_feed.py`는 실제 권한 있는 공급자를 위한 정규화 틱 → 빈 간격을 생성하지 않는 계약별 봉 → 원자적 런타임 저장 경로입니다. 현재 연결된 실제 선물 틱 어댑터는 없습니다. `/api/v1/live/{asset}/{contract}/bars`는 실제 저장된 자료만 반환하며 수집만으로 실시간을 주장하지 않습니다. 기존 상태 SSE는 재조회 알림이며 시세 스트림이 아닙니다.

`services/integration/futures_options.py`는 실제 CME 루트/계약 검증과 Black-76 가격·IV·Greeks를 제공합니다. 관측 체인이 없어 화면은 권한 필요 상태입니다. 계산값은 DERIVED, Black-76는 유럽형 가정이며 딜러 감마 부호를 생성하지 않습니다. ETF/지수 옵션 대체는 거부합니다.

## 실행 및 검증

설치와 정상 사용은 [팀원 안내](team_dashboard_setup.md)를 따릅니다. 실행기는 `npm run start`를 사용하며 API·프런트엔드 건강 확인 후 브라우저를 엽니다. 토큰으로 보호한 로컬 감독 서비스가 중복 실행과 자신이 소유한 프로세스의 종료를 관리합니다. 캐시·로그·운영 데이터는 무시된 경로에만 씁니다.

검증 명령(Windows에서는 `.venv/bin/python` 대신 `.venv\Scripts\python.exe`):

```bash
.venv/bin/python -m pytest tests/test_part8_dashboard.py tests/test_part8_runtime_portability.py tests/test_part5b1_api.py tests/test_part5b1_portability.py tests/test_part5b2_integration.py tests/test_part7_strategy_engine.py -q
.venv/bin/python -m pytest tests/test_part6c_finalization.py -q -k 'part6a_frozen_commit or part6b_frozen_commit or all_frozen_part6b_tracked or exact_asset_and_cross_asset_packages or development_calibration_and_threshold_governance or cl_has_no_fabricated or unverified_target_session or monthly_outputs_complete or current_probabilities_bounded or no_exact_futures_price or dashboard_has_assets or unsupported_event_probabilities or no_arbitrary_score or manifest_is_deterministic or required_component_contract or ready_for_part7'
npm --prefix terminal run typecheck
npm --prefix terminal test
npm --prefix terminal run build
```

프로덕션 생명주기 테스트는 실제 API·스케줄러·Next를 격리 포트에 띄우고 준비 후 브라우저 호출, 재사용, 종료 후 포트 해제를 검사합니다. 데스크톱 없는 테스트에서 브라우저 호출은 파일 기록으로 관측합니다. Chromium은 별도로 실제 화면을 검증합니다. 새 복제 테스트는 추적 파일만 임시 디렉터리에 복사하여 모든 자산 API·차트를 확인합니다.

전체 pytest는 무시된 Part 6B OOS/Part 6C 재생성 산출물을 요구하고 모델 적합 테스트를 포함하므로 실행하지 않았습니다. 필요한 연구 산출물을 가진 별도 연구 환경에서 사용하는 명령은 `.venv/bin/python -m pytest`입니다. 대시보드 설치를 위해 그 파일을 재생성하지 않습니다.

## 남은 외부 조건

실제 계약 시세/선택 계약 사양/계좌자산, CME 옵션 권한, 공식 미래 이벤트 범위 및 컨센서스, 일부 펀더멘털·날씨·뉴스 공급자가 미연결입니다. 이 상태에서는 연구 모드를 제공하고 정확한 실행 가격·수량을 생성하지 않습니다. Windows 네이티브 설치·바탕화면 더블클릭은 이 Linux 환경에서 실행하지 못했습니다. 따라서 `ready_for_competition_dashboard=false`를 유지하며 계약 구현 완료와 최종 배포 검증을 구분합니다.

선택 Chromium UI 검증은 테스트 환경에만 `pip install playwright`를 설치한 뒤 실행 중인 앱에 대해 `python scripts/smoke_part8_browser.py`를 사용합니다. Chromium이 PATH에 없다면 Playwright의 브라우저 설치가 필요합니다. 격리된 테스트 포트에는 `--web http://127.0.0.1:13000 --api http://127.0.0.1:18000`을 지정합니다. 이 경우 브라우저 테스트가 요청 주소만 실제 테스트 API로 라우팅합니다. 스크린샷과 결과는 무시된 `data/runtime/terminal/browser-smoke/`에 저장됩니다.
