# Work8 구현 인계

시작 HEAD `5d6c3ad4e5c03f6c891255e6a7843f1773249a61`, branch `axis-s0-s5-evidence-hardening-20261017`, Draft PR #4 유지. 시작 CI run 39059057753 4/4 성공 확인. 직전 변경 파일 37개를 GitHub compare로 확인했다. 팀원 gold HEAD `63db5c540d0aab64505fc61ce447ce2143c4380a` 보존.

## 실제 완료

- 기존 Gold Telethon/MTProto·분류·중복 제거·저장 재사용. `local_news.py`는 기존 UI 읽기 전용 GET과 기존 JSONL export를 받고, 측정 수신 시각·메타데이터·오류 상태를 SQLite hash chain으로 저장한다. 계정 인증/새 수집기는 구현하지 않았다.
- 뉴스 지연·손상·오류는 뉴스 기능만 비활성화한다. 합성 NewsEvent → 기존 변환기 → 영속 inbox → 숫자 분석 → MNQ 연구 계산 시험 통과.
- `price_forward.py` 및 `work8_forward` 실행 도구: 노출 archive/context 분리, 실행 코드·규칙 사전 동결, 새 봉 수신 시점 기록, 중복/미래/backfill/순서/변조 검사, 가격/뉴스/SMA20/무거래 × 비용 1/2/4 평가, 손익·낙폭·승률·PF·payoff·CVaR·국면별 집계. 기존 ML ForwardLedger는 보존했다.
- `PaperSession` 및 `work8_paper`: 기존 FakeBroker의 보호·체결을 연구보다 먼저 수행, 명시적 로컬 fake 주문, 상태 투영, 전체 주문/체결/재무 원장 seal, 완료 요청 중복 반환, 미완료 요청 재주문 차단, 소유자 lease 이후 재시작 복구.
- 실제 ProgramGarden SDK에서 **새** paper 상태 계약 3건 실행 및 Python 동등성 확인. 기존 Import/Export·Work7 5case는 재감사하지 않았다.
- 시간 누출 수정: 늦게 받은 신호가 이미 지나간 봉 시가에 체결되지 않도록 기존 FakeBroker를 보강하고 Forward에도 동일 원칙 적용. 이를 겨냥한 회귀 시험 포함.

## 구현 완료·운영 미실증

- Gold 연결 도구의 실제 두 채널 뉴스 E2E: Telegram 인증 및 실행 중인 Gold가 제공되지 않아 `BLOCKED_EXTERNAL`. 이번 실제 뉴스 수신 0건. 합성 시험을 실제 수신으로 표시하지 않는다.
- 가격 독립 OOS: 새 독립 봉 0건, 성과 승인 0. 기존 LS72봉은 노출 warmup context로만 제공. 기준·학습 기간·기존 모델 해시·가설 24건의 의미는 `LOCAL_RUNBOOK.md`에 기록.
- ProgramGarden 실제 데스크톱 executor: `IMPLEMENTED_UNVERIFIED`. 새 관찰 workflow는 SDK에서 검증했지만 사용자 앱 실행은 별도. 외부 모의계좌·실주문·클라우드 사용 0.

## 테스트와 수용

최종 로컬 전체 trading **852개 통과**(Work7 821+신규31), 실제 SDK 신규3건 통과. 테스트 로그·JUnit·SDK receipt는 같은 디렉터리의 증거를 참고한다. CI는 이 소스 커밋 뒤 실행되므로 최종 SHA/run/job 결과는 PR #4의 Work8 부분과 사용자 최종 인계에 기록한다. 커밋 전 문서에 CI 성공을 미리 쓰지 않는다.

기존 공식 역사 원장 18/25와 Work7 개정 **22 PASS_TESTED + 1 ACCEPTED_BY_POLICY =23/25**를 그대로 유지한다. 신규 게이트 승격 0, 정책 변경 0. `s04/active_acceptance.json` 포인터 및 Work7 원장 파일은 변경하지 않는다. macro receipt/vintage와 실제 뉴스 반응 성능 두 항목은 계속 외부 차단이다. 연구 소프트웨어 성공은 수익성·실주문 적합성 승인이 아니다.

| 대시보드 | Work7 | Work8 | 남은 작업 |
|---|---:|---:|---|
| Axis1 | 80% | 80% | 실제 뉴스 입력 증거·매크로 provenance |
| Axis2 | 85.33% | 85.33% | 독립 가격 Forward·실제 뉴스 비교·성과 검토 |
| Axis3 | 45% | 45% | 실제 ProgramGarden 앱 실행·사용자 환경 복구 확인 |
| S0 | 80% | 80% | macro receipt/vintage |
| S1 / S2 | 100% / 100% | 100% / 100% | 기존 수용 승계 |
| S3 | 80% | 80% | 실제 뉴스 반응 실증 |
| S4 | 100% | 100% | 소프트웨어 집중 장애·복구 수용 승계 |
| S5 | 20% | 20% | 새 독립 데이터·완료 거래·국면 표본 |
| S6 | 45% | 45% | 데스크톱 executor 및 사용자 로컬 실행 |

완성률의 기존 분모를 임의 변경하지 않았다. 이번 신규 구현 진전은 별도 체크 목록으로 기록한다: Gold 연결 소프트웨어/장애 격리 PASS_TESTED, S5 동결·수신·평가 도구 PASS_TESTED(합성), S6 local lifecycle/새 SDK PASS_TESTED. 실제 입력/독립 성능/앱 실증은 위 표와 구분한다.

WSL2 24시간 장기 시험은 미검증 이력 그대로다. 다시 필수 조건으로 만들지 않는다. Work7 집중 장애·복구 증거를 승계하며 이번 전체 회귀 테스트에서 기존 안전 테스트도 유지한다. G_INT3 및 외부 실행 승인은 계속 BLOCKED다.

## 다음 Work 시작 순서

1. 최신 PR #4 HEAD·CI와 이 Work8 변경 파일부터 확인한다. Work7/8 완료 감사·정적 동등성·LS 재생을 반복하지 않는다.
2. 사용자 로컬 Gold 인증 → 기존 Start-Local 실행 → `work8_gold_connect` 한 건 이상의 실제 source/received/classified/stored/bridge receipt와 MNQ 결과를 보관한다. `LOCAL_RUNBOOK.md` 명령을 사용한다. 인증 입력은 사용자가 직접 한다.
3. 새 가격 봉이 도착하기 전에 현행 소스 SHA와 실행 해시를 동결한다. 새 동결 원장으로 `work8_forward observe`를 진행한다. 과거 966·WFO·LS 데이터를 새 OOS로 넣지 않는다. 뉴스가 없어도 가격 관측은 계속한다. freeze 후 소스가 바뀌면 기존 계획을 조용히 수정하지 말고 새 버전을 만든다.
4. ProgramGarden 앱에는 생성된 새 `workflow.json`만 Import하여 관찰 CodeNode를 실행한다. broker/credential 노드를 추가하지 않는다. 실제 앱 결과를 확보하기 전 S6 앱 실증을 통과로 바꾸지 않는다.
5. `STARTED` 미완료 paper 요청은 자동 재실행하지 않는다. 로컬 원장·주문·체결을 검토하여 원인을 해결한다. 안전 원장 검증이 실패해도 독립 가격 연구 코드는 사용할 수 있다.

인계 시점에 대규모 신규 작업은 시작하지 않으며, 검증된 변경과 남은 외부 항목을 저장한다. 다음 세션에서는 구현된 도구를 이용한 실제 입력·Forward 자료 확보에 집중한다.
