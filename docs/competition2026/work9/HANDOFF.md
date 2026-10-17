# Work9 구현·검증 인계

기준 HEAD `6af8c59f7d4b0f38295ccf5bd89cf36def6275e7`, branch `axis-s0-s5-evidence-hardening-20261017`, Draft PR #4 유지. 시작 CI39060716704는 4/4 SUCCESS였다. Work8 완료 감사·LS archive replay·ProgramGarden 동등성 검증은 재수행하지 않았다.

## 실제 완료한 개발

- `live_bars.py`: 기존 OVC 파서 재사용, event/receive UTC 분리, 틱·거래량·계약 검증, 세션+누적량 기반 중복/연속성, 연결 후 완전한 5분 구간만 집계. 고유 거래 ID는 가정하지 않는다.
- 기존 o3103 `fetch_page`와 Work7 Chicago END 정규화·5분 집계를 재사용한다. OVC 수량 연속이면 OHLCV 전부 일치 확인, OVC 수량 불완전이면 진단과 분리하고 실제 최신 완성 차트량을 사용한다. 단절/역순/지연/모호한 시각/누락 분봉은 제외한다. 과거 cursor 수집은 없다.
- `live_forward.py`: Work8 평가 코드는 그대로 두고 실제 `PriceForward.observe()`로 전달한다. 기대 정책 해시, 계약, freeze, 시간·수신·중복 조건을 재검사한다. 별도 append-only capture 원장, atomic append와 연계한 crash recovery, OS writer lock을 추가했다.
- `work9_ls_forward.py`: 기존 DEMO 인증/OVC 구독/o3103만 사용하는 실행 프로그램. 기본 900초, `--continuous` 명시 시 Ctrl+C까지 새 완성 봉을 자동 기록한다. REST 조회 중에도 별도 receiver가 이벤트를 받고, 조회 중 도착한 이벤트까지 검사 후 전달한다. 재연결 backoff·부분 구간 폐기·queue overflow 차단·구독/무수신 timeout을 구현했다.
- Gold inbox는 선택적으로 SQLite 읽기 전용 복원을 사용한다. 뉴스 정상/없음/오류/오래됨 각각에서 가격 관측을 계속한다. 기존 프로세스에 명령하거나 Gold API를 호출하지 않는다.

Windows 명령·입력 경로·운영 상태의 의미는 `WINDOWS_RUNBOOK.md`에 모두 기록했다. 기존 개발 저장소와 Work8 체크아웃을 초기화하지 않고 별도 worktree에서 실행하는 절차다.

## 검증과 외부 차단 구분

| 항목 | 결과 | 증거/한계 |
|---|---|---|
| 신규 자동 연결 테스트 | PASS_TESTED, 48개 | 합성 OVC/REST, 비동기 socket→chart→기존 evaluator→SQLite append 포함 |
| 전체 trading 회귀 | PASS_TESTED, 900개 | Work8 852 + 신규48; 실제 데이터 수집 증거와 구분 |
| CLI 인증 부재 | PASS_TESTED | private QA 원장만 사용, BLOCKED_EXTERNAL/exit2/추가 관측0, network0 |
| 실제 LS DEMO 수신 | BLOCKED_EXTERNAL | Work 환경에 DEMO 키 없음. 실제 가격0·실제 Forward 신규 관측0 |
| 사용자 Gold | USER_REPORTED | 두 채널 접근 검증·기존40건·connected=true. Work9에서 사용자 파일/프로세스 접근0, 신규 실시간 뉴스는 미검증 |
| 사용자 기존 Forward | 보존 | 04:42 KST freeze 및 hash는 사용자 보고. 원본 접근/수정0. 동결 코드 불변 확인과 private QA 원장 시험은 별도 |
| 신규 CI | 소스 커밋 후 확인 | 최종 SHA/run/jobs는 PR #4 Work9 부분과 사용자 최종 인계에 기록. 사전 성공 표시 없음 |

인증 부재를 시험한 private QA 원장은 실제 사용자 원장이나 운영 관측으로 승격하지 않는다. 합성 시각/가격/뉴스를 실측 데이터라고 주장하지 않는다. 시장 휴장/실수신 부재에서 관측0을 유지한다. 신호·성과·실행 승인은 모두 false다.

실패 후 해결한 항목: 신규 단독 연결 중단 시험에서 `websockets.exceptions`의 지연 import 의존성이 드러났다(47 PASS/1 FAIL). 명시적 예외 클래스 import로 수정한 뒤 신규48 및 최종 전체900을 통과했다. 실패 로그를 성공 실측으로 사용하지 않았다.

## 동결 보존과 안전 경계

사용자 보고 정책 해시 `8c5ea2f04b9e579960e9f89aa6aaf7f164f5609af283f1a03c2d2b987f6ed1f7`를 CLI 필수 입력으로 사용한다. 정책이 다르면 원장 생성·이전·동결을 하지 않고 실패한다. Work8 고정 실행 파일11개와 기존 `ls_mnq_ws_probe.py`, `ls_mnq_history.py`, `work8_forward.py`, `work8_gold_connect.py` 총15개를 기준 Git tree blob과 비교해 불변을 확인했다. 새 코드가 평가 규칙을 조용히 바꾸지 않는다. 실제 Windows 원장은 열지 않았다.

기존 원장은 유효 신규 관측만 append한다. 준비 후 중단이 발생하면 재시작 때 이미 원자적으로 저장된 관측만 확인하며, 저장되지 않은 과거 준비 봉은 ABANDONED로 끝낸다. 보호·주문·계좌 API는 존재하지 않는다. 읽기 목적 HTTP POST는 OAuth와 o3103 프로토콜뿐이다. 키·토큰·원본 응답은 로그/보고서/GitHub에 저장하지 않는다.

24시간 연속 PC 가동이나 과거 WSL2 24h 완료 증거를 필수 조건으로 다시 도입하지 않는다. 기존 집중 장애·복구 회귀는 유지한다. Draft 병합·실계좌·외부 모의계좌 주문·유료 서버 생성·배포는 0이다.

## 진행률 대시보드

| 지표 | 이전 | 현재 | 남은 작업 |
|---|---:|---:|---|
| 공식 역사 / 개정 수용 | 18/25 /23/25 | 18/25 /23/25 | 개정22 PASS_TESTED+1 ACCEPTED_BY_POLICY, 이번 승격0 |
| Axis1 | 80% | 80% | macro provenance·실시간 뉴스 반응 자료 |
| Axis2 | 85.33% | 85.33% | 실제 신규 가격 Forward·독립 성능 표본 |
| Axis3 | 45% | 45% | 실제 ProgramGarden 앱 executor |
| S0 / S1 / S2 / S3 / S4 | 80/100/100/80/100% | 80/100/100/80/100% | 기존 정책 게이트 유지 |
| S5 | 20% | 20% | 연결 소프트웨어 구현·시험 완료, 실제 신규 관측과 성능 검증 남음 |
| S6 | 45% | 45% | 기존 FakeBroker/SDK 증거 승계, 사용자 앱 미실증 |

실제 자료가 필요한 게이트를 코드 구현만으로 승격하지 않았다. S5 구현 진전은 48개 시험과 실행 가능한 자동 연결기로 별도 기록한다. 최소 관측량은 기존 정책의 1,000봉·100 closed trades·20 UTC 관측일이며, 도달 후에도 독립 검토가 필요하다.

## 다음 Work 순서

1. PR #4 최신 HEAD·CI·Work9 변경 목록을 확인하고 완료한 Work7/8/9 감사를 반복하지 않는다.
2. Windows Runbook으로 별도 worktree를 만들고, 사용자 본인이 DEMO 키 파일과 기존 Forward DB 전체 경로를 지정한다. 원장/Gold 프로세스를 초기화하지 않는다.
3. 900초 제한 실행에서 인증·정확한 심볼·이벤트/수신 시각·chart confirmation·COMMITTED 결과를 확보한다. 휴장/무수신이면 실제 관측0을 그대로 기록한다.
4. 정상 수신이 가능하면 사용자가 `--continuous`를 실행한다. 새 봉마다 수동 observe 명령이 필요 없다. 중단 시 누락 기간은 소급 관측하지 않는다.
5. 사용자 생성 capture 원장의 source receipt와 Forward append를 대조한 뒤 실제 데이터 실증 상태만 갱신한다. 신규 수익성/거래 적합성은 충분한 자료와 독립 검토 전 승인하지 않는다.

대규모 신규 작업은 시작하지 않고 검증한 결과와 실행 절차를 저장한다. 다음 세션은 실측 수신 및 안전한 자동 관측의 운영 증거 확보부터 이어간다.
