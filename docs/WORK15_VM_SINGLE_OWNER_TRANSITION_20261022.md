# Work15 VM 단일 주문 소유권 전환 — 2026-10-22

기준 브랜치: `work15-programgarden-model-inference-20261018`, 기준 SHA `32505c14020e62c3f26a2911dc05cb100fbfadf2`.

## 실제 변경

- ProgramGarden 동일 프로젝트 `944f856b-4884-40eb-be99-91d55790aa82`의 기존 75노드·77연결은 `Work15 VM 전환 전 원본 백업 2026-10-22` 프리셋과 JSON으로 보존했다. 사용자 제공 `83dfef35-e71a-4f2c-80e2-e6fac860effb`는 과거 workflow ID이며 새 프로젝트를 만들지 않았다.
- 새 저장 버전은 같은 프로젝트의 날짜별 프리셋이다. 브로커/주문/취소/청산/SDK 실시간 노드를 활성 정의에서 제외하고 HTTP 기반 제어·신호·결과 조회로 전환했다. 기존 계좌·인증 객체 자체는 변경하지 않았다.
- 4모델·5전략 계산 API와 원래 다수결·방향·동적 수량·지정가·보호 계획 검사 로직을 재사용한다. PG가 호출·검증·분기를 담당하며 모델 실행 코드를 PG에 복제하거나 새 전략을 만들지 않는다. 최종 브로커 사실·승인·SDK 전송은 VM에서 재검증한다.
- API 주소는 기존 HTTPS origin과 Work15 AI Service credential reference를 재사용한다. VM 내부 localhost는 PG 주소로 사용하지 않는다.

## HTTP 계약

`POST /v1/programgarden/entry/execute`

```json
{"command_id":"<64자리 hex>","generation":1,"dry_run":true}
```

클라이언트가 가격·수량·방향을 지정할 수 없다. 최신 4모델/5전략 서버 계획을 다시 구성하고 정확한 command ID·세대를 대조한다. `dry_run=true`는 어떤 상황에서도 예약·재무장·SDK 전송을 하지 않는다. 기본 워크플로우는 이 상태로 저장한다.

`GET /v1/programgarden/execution-status?command_id=<64자리 hex>`

명령 저널의 상태·시도 횟수와 브로커/보호 상태를 조회한다. ACK만으로 체결을 인정하지 않으며 체결 여부는 기본 `null`이다. 최신 REST로 대조된 해당 명령의 보호 포지션이 있을 때만 실제 체결 가격·수량과 `fill_confirmed=true`를 제공한다.

기존 `/entry/claim` 및 PG `/order-result`는 VM 소유권 모드에서 차단된다. PG가 브로커 ACK를 대신 생성할 수 없다. 기존 브로커 이벤트 감사/REST–TC 대조는 유지한다.

## 중복 전송·복구

1. 기존 서명·계좌·현재 SDK 세션 DEMO 여부·보호 전송 준비·잠금·브로커 최대 수량·가격과 최신 모델/세대를 확인한다.
2. SQLite `BEGIN IMMEDIATE` 안에서 명령 `VM_RESERVED_NOT_SENT`, 진입 위험 계획, 서명된 보호 동의, 거래일, 진입 전 평가액을 함께 저장한다. 일부 기록 실패 시 전체 롤백한다.
3. 정확한 SDK 요청 해시와 예약 상태를 비교하는 한 번의 CAS로 `UNKNOWN_RECONCILE_REQUIRED`, attempts=1로 바꾼 후 SDK를 호출한다.
4. ACK는 `ACK_NOT_FILL`일 뿐이다. 타임아웃·응답 불명은 UNKNOWN을 유지한다. 같은 ID의 반복 요청·프로세스 재시작은 기존 상태만 반환하며 재전송하지 않는다.
5. 예약 후 전송 전에 재시작/제어 변경이 생기면 예약도 미해결로 취급한다. 자동 재개하지 않는다. 다음 신규 진입은 직전 SDK 전송 종료 뒤 **새로 시작한** 브로커 대조 수집이 완료돼야 한다.
6. 기존 프로세스 소유권 flock과 동일 저널/SDK 세션을 사용하며 신규 주문 워커/daemon은 추가하지 않는다.

## 위험관리·보호

기존 동적 수량·ATR 1.5배 손절·ATR 3배 익절·15분 시간 청산·진입 전 평가액 대비 -10%/-15% 청산 조건을 변경하지 않았다. signed LiveAdmission의 수량 상한은 검증된 후보 수량을 포함하므로 전송 경계의 구형 고정 1계약 제한을 제거하면서 서명/브로커 한도는 유지한다.

VM 진입은 `entry_owner=WORK15_VM`인 별도의 유효한 운영 서명이 필요하다. 기존 PROGRAMGARDEN 서명을 조용히 전환하지 않는다. 기존 포지션의 과거 PROGRAMGARDEN 보호 동의는 계속 검증할 수 있게 유지하며, 보호 실행은 진입 잠금/PG lease/새 모델과 독립적으로 고정 계획·실제 체결 수량을 사용한다.

## 비주문 검증

관련 신규/전송/다계약/보호/동적 수량 39개 검사 통과. 실제 LS 요청은 전부 fake SDK로 대체했다. 동시 중복, 승인 실패, 시간 초과, 예약 롤백, 예약 후 중지, 재시작, 부분체결 수량 초과 청산 차단, 청산 실패 재전송 방지를 포함한다. 실제 lifespan에서 생성한 thread-bound 브로커 SQLite 저널을 HTTP 상태 조회가 같은 이벤트 루프에서 읽는 검사도 포함한다.

기존 `test_work15_signal_service_regression.py`의 5개 실패는 기준 SHA 원본 service에서도 동일하게 재현됐다(과거 단일 SHADOW 예측을 전제로 한 기대값). 기존 `test_work15_protection_admission_attestation.py` 2개 실패도 기준 SHA 원본 PaperExecution에서 동일했다(기존 REST 보호 스냅샷 변경에 맞지 않는 테스트). 이 테스트를 합격시키기 위해 운영 조건을 바꾸지 않았다.

PG 35노드 초기 전환 버전은 실제 Cloud Running에 진입해 과거 브로커 초기화 Error를 벗어났다. 제어 시작은 guard에서 BLOCKED 처리됐고 신규 VM 상태 endpoint는 아직 배포 전이라 HTTP 404를 표시했다. 실행은 중지했다. 최종 버전에는 명령별 조회·시작 응답 상세 표시를 보완했다. 새 VM API/실제 보호청산 통합 성공으로 판정하지 않는다.

## 배포와 남은 차단

Cloud 콘솔은 `Site Unavailable`로 직접 SSH에 들어갈 수 없었다. 이는 VM 중단 증거가 아니다. VM 실제 배포/환경 확인은 미완료다.

`scripts/work15_deploy_vm_owner.py`는 기존 4개 서비스·잠금=1·최신 브로커 FLAT/미체결 0/UNKNOWN 0/PG lease 비활성을 확인한 뒤에만 fast-forward 및 work15-ai 재시작을 허용한다. unit 설정은 비공개 백업하고 다른 3개 서비스를 재시작하지 않는다. 토큰/계좌/서명 값을 출력하지 않는다.

배포는 `WORK15_ENTRY_EXECUTION_OWNER=WORK15_VM`, `WORK15_ENTRY_DEPLOY_LOCK=1`, `WORK15_VM_ENTRY_DISPATCH_ENABLED=0`을 설정한다. 서명/키를 생성·갱신하거나 잠금을 풀지 않는다. 별도 실제 주문 승인 전까지 이 설정과 PG `dry_run=true`를 유지한다.

실제 가동 전에는 VM 배포 확인, 최신 브로커/보호 준비, 전략·계좌·VM 소유권을 정확히 지정한 유효 서명, 별도 사용자 실행 승인이 필요하다. 실제 주문·체결·청산 검증은 이번 작업에서 수행하지 않았다.
