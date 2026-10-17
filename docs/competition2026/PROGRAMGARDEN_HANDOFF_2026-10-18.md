# 2026-10-18 ProgramGarden 이관 절차 — 주문·계좌 연결 없는 오프라인 검증

이 문서는 내일 수행할 절차다. **Windows 앱 import, hosted 네트워크, 클라우드 배포는 아직 검증하지 않았다.** 현재 인계는 오프라인 수용 범위이며 G-INT3 BLOCKED, G-INT4 BLOCKED_BY_HOST_ACCESS, G-INT5 CLOUD_HOSTING_PENDING_COUPON이다. 모델·전략 승인 0, execution_permitted=false. 10월19일에도 자동 활성화하지 않는다. 별도 명시적 권한 없이 다음 단계·계좌 연결로 진행하지 않는다.

## 1. 코드·원본·호스트 고정

Draft PR #3의 Beta 브랜치를 사용하고 competition-mnq-2026/NASDAQ100/gold를 변경하지 않는다. BETA_ENGINE_CLOSEOUT와 BETA_TEST_CI, BETA_IMPLEMENTATION_MANIFEST를 확인한다. R1 ZIP SHA256은 `950474baa0a22c2820aa1afb1daf0240f789e4d45bda90ea5f745a2627e828e1`, manifest 226항목이다. 원본·동결 모델·실패 DB를 수정하지 않는다. 결과 폴더는 매번 새로 만든다.

Python 저장소 실행은 **WSL2 Ubuntu의 ext4 경로**에 둔다. `/mnt/c`·공유/NFS·동기화 폴더·다른 프로세스가 복사 중인 main DB는 검증된 대체 저장소가 아니다. Python3.12+와 `SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE`/Connection.setconfig를 확인한다. Windows 네이티브 Python에는 이 POSIX flock 실행기를 그대로 이식했다고 가정하지 않는다. Dockerfile은 Python3.12 후보 구성일 뿐 이미지 build/run 및 영속 mount 검증은 미실시다. 무료 쿠폰 미지급 상태에서 유료 자원을 만들지 않는다.

## 2. 먼저 JSON만 가져오기

1. 새 ProgramGarden **개발용** workflow를 만들고 자동 시작·스케줄을 끈다. 계좌/브로커/주문/취소 노드를 넣지 않는다.
2. 최종 실제 재생의 `beta_programgarden_no_trade.workflow.json`을 가져온다. StartNode와 CodeNode만 있어야 한다. `beta_actual_handoff.json`과 연결된 hash를 대조한다.
3. 한 번의 수동 dry-run으로 CodeNode 결과를 확인한다. 기존 decision.schema.json에 맞는 RESEARCH/MNQZ26/FLAT/quantity0/execution_permitted=false가 그대로 나와야 한다. 이 결과는 현재 시세·현재 매크로 판단이 아니다. freshness/PIT false, 실뉴스·Forward·독립OOS 부재 표시를 유지한다.
4. 앱 import 거부·CodeNode 스키마 차이·hash 불일치·노드 오류는 BLOCKED로 기록한다. 주문 노드를 추가하거나 잠금을 제거해서 통과시키지 않는다. SDK 2.6.5/core2.6.2/finance2.0.2와 앱의 실제 버전을 따로 적는다.

## 3. Python 실행기 준비 — 유한·로컬 전용

연구 재생과 로컬 RPC는 서로 다른 새 원장을 사용한다. R1의 60일 virtual-clock lease를 실제 heartbeat lease로 복사하지 않는다.

```sh
# 매번 존재하지 않는 새 출력 폴더 사용. R1은 검증한 ZIP의 추출 경로.
python -m services.trading.bplus.w3.shadow \
  --study R1/study --archive R1/archive --out NEW_SHADOW \
  --max-events 20 --seconds 120
python -m services.trading.bplus.w3.shadow --inspect NEW_SHADOW

# 전체 2325시점 재생과 별도 감사 검증. 원본 model 재학습 없음.
python -m services.trading.bplus.w3.replay \
  --study R1/study --archive R1/archive --out NEW_FULL_REPLAY
python -m services.trading.bplus.w3.audit_verify \
  --audit NEW_FULL_REPLAY/transactions.audit.jsonl --out NEW_AUDIT.json
python -m services.trading.bplus.w3.pg_handoff \
  --replay-root NEW_FULL_REPLAY --repo-commit REVIEWED_40_CHAR_SHA --out NEW_HANDOFF.json
```

Shadow의 시간 한도는 이벤트 사이에서 확인하는 유한 한도다. 진행 중인 SQLite syscall까지 즉시 선점한다는 의미가 아니다. 상태 확인은 `--inspect`를 사용한다. 해시가 확인된 terminal_receipt를 우선하며 오래된 ACTIVE heartbeat는 실행 중 증거가 아니다. stop 파일·SIGINT/SIGTERM은 신규 이벤트를 멈춘다. 손상 상태에서 재시작·복구·재주문을 자동 반복하지 않는다.

RPC가 필요하면 전용 비공개 폴더를 만들고 로컬 capability를 임시 생성한다. 이 값은 증권사 키가 아니며 로그·문서·Git에 저장하지 않는다. capability 파일은 chmod600으로 두고 workflow 작업이 끝나면 폐기한다. 실제 source/model pin은 선택한 오프라인 입력 manifest에서 가져오며 현재 시세 연결 성공으로 표시하지 않는다.

```sh
python -m services.trading.bplus.w3.supervisor \
  --ledger PRIVATE_NEW_DIR/offline.sqlite3 --initialize-new \
  --source-hash REVIEWED_SOURCE_SHA256 --model-policy-hash REVIEWED_MODEL_SHA256 \
  --status-path PRIVATE_NEW_DIR/status.json --owner pg-offline-A \
  --seconds 300 --stop-path PRIVATE_NEW_DIR/operator.stop \
  --port 8765 --capability-file PRIVATE_CAPABILITY_FILE \
  --snapshot-root PRIVATE_NEW_DIR/snapshots
```

`--initialize-new`는 기존 DB에 사용하지 않는다. 재시작은 같은 source/model/role/policy pins, 기존 DB와 원래 audit를 요구한다. 만료 전 소유자 인계는 거부한다. 불완전 감사 TX/손상/UNKNOWN은 검토 대상이며 파일 삭제·empty reset·자동 재시도로 해제하지 않는다. KILL은 신규 진입 정지이며 외부 취소·청산 명령이 아니다. FakeBroker의 보호 stop/TP와 E0 위험 상태를 임의로 덮어쓰지 않는다.

## 4. Windows 앱 ↔ WSL2 localhost 확인

ProgramGarden의 HTTPRequestNode가 실제로 **Windows 데스크톱에서** 실행되는지 먼저 확인한다. 원격 hosted executor의 127.0.0.1은 사용자 PC/WSL이 아니다. Windows→WSL localhost 전달이 실패하면 BLOCKED_BY_HOST_ACCESS다. public tunnel·0.0.0.0 bind·방화벽 개방으로 우회하지 않는다. 실행기는 loopback IP만 허용한다.

허용된 로컬 executor에서만 `http://127.0.0.1:8765/w2/v1`에 POST한다. 헤더는 Content-Type application/json, X-W2-Local-Capability **<PRIVATE_EPHEMERAL_VALUE_REDACTED>**다. 완전한 요청은 `services.trading.bplus.w2.contracts.make_request`로 생성한다. 정적 문자열을 임의 편집하면 request_hash가 달라져 거부된다.

```python
from services.trading.bplus.w2.contracts import make_request
request = make_request('STATUS', {}, role='RETROSPECTIVE',
    request_id='oct18-offline-status-001', manifest_hash=actual_status_manifest_hash)
```

먼저 STATUS만 확인하고 broker_nodes0/account_requests0/execution_permittedfalse/미연결 상태를 기록한다. 다음 PROCESS는 오프라인 계약을 따르는 저장된 event만 사용한다. 동일 request_id 재전송 결과가 일치해야 하고 다른 payload는 거부돼야 한다. 실제 계좌나 실시간 feed 인증으로 해석하지 않는다. KILL은 로컬 halt 저장, SNAPSHOT은 설정된 새 QA 목적지에 SQLite backup API로만 기록한다. capability 없는 요청·잘못된 manifest/role/contract·공개 bind는 실패해야 한다.

실제 SDK 로컬 대조는 다음으로 재현한다. 이 명령의 SYNTHETIC_QA 승인 fixture는 실제 운영 승인과 관계없다.

```sh
python scripts/validate_w3_hybrid.py
python -m pytest -q tests/trading/bplus/test_beta_offline.py tests/trading/bplus/test_w3_pg_handoff.py
python -m services.trading.bplus.w3.faults --out NEW_FAULT_QA
```

## 5. 이관 후에도 남는 승인 게이트

| 게이트 | 필요한 별도 실증 |
| --- | --- |
| G-INT3 | 최종 호스트/영속 저장소에서 통합 owner·audit·backup/restore·충돌/강제종료·관련 복구·24h 검증. 과거 W1/W2 손상 원인은 여전히 UNDETERMINED |
| G-INT4 | 실제 앱 import·실제 executor 위치·허용된 localhost 통신·버전별 동등성. 로컬 SDK PASS와 분리 |
| G-INT5 | 쿠폰/무료 호스팅 권한 및 실제 자원 확보 후 배포·영속 mount·장기 관측. 현재 미배포 |
| 모델/거래 | 독립 Forward/OOS/PIT/데이터 권한·허용상품 검증과 별도 사용자 승인. 현재 승인0, 모든 계좌 접근·외부 주문0 |

각 작업의 실행 UTC/KST, 코드 SHA, 앱/SDK/Python/SQLite 버전, 환경, 성공/실패 건수, 원장/감사/스냅샷 hash, 차단 원인을 새 receipt로 남긴다. 미실행 항목은 미실행으로 기록한다. 내일 앱 이관 성공도 실제 주문 활성화를 허가하지 않는다.
