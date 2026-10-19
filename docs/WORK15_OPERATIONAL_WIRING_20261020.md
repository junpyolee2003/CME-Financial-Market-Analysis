# Work15 운영 연결 배치 — 2026-10-20

기준: `1da7aeb2c04de8d4fb197a0f5c103473299deb40`, 기존 Work15 브랜치.
모델·연구 결과·동결 원장·대회 계좌 연결을 바꾸지 않는다.
승인 전략은 여전히 0개이며, 별도의 명시적 DEMO 승인 전 주문하지 않는다.

## 구현된 경로

- 기존 OVC 수신 루프가 HTTP 차트 응답을 기다리지 않도록 분리했다.
- OVC 분봉은 한국/Chicago 체결 시각 일치, 2초 이내 수신, 전체 분봉 수신,
  사후 watermark, 체결량/누계 연속성, 실제 MNQ CME 만기·틱을 검사한다.
- 통과한 OVC 분봉만 `/v1/observations`로 전달한다. 전송 재시도는 SQLite
  outbox의 동일 본문·최초 수신 시각을 사용한다. 과거 수신 시각을 만들지 않는다.
- o3103 완전 일치는 OVC 분봉 정의의 필수 조건에서 분리했다. 정확 비교와
  지연 재비교는 유지하며, 지연 재검사에서 일치한 증거도 저장한다.
- 이 정책은 **수신된 OVC 체결 기준 운영 분봉**이다. 거래소 전체 체결이나
  o3103 집계 방식과 동등하다고 주장하지 않는다. 제공된 5개 표본만으로
  공급자 집계 차이의 원인이 확정되지는 않았다. 새 이중 시계 검사가 실패하면
  분봉을 차단한다. 차트 값으로 OVC 가격/거래량을 덮어쓰지 않는다.

기존 `work15-ai` 안에서 Finance SDK 2.0.6 조회·TC 수신·보호 감독이 실행된다.
시세 수신기의 실제 토큰을 SDK 공식 token provider로 소비하며 OAuth 발급자는
늘리지 않는다. 다른 journal 소유자가 있으면 잠금 실패로 차단한다.

계좌 조회는 CIDBQ01500/03000/01800/02400 전체 페이지, 응답 코드, 실제 계좌
해시, terminal header, 중복 행, TC 구독 ACK, 수집 시각을 검사한다.
00707/오류/누락 header/계좌 불일치를 무포지션으로 해석하지 않는다.
보유 진입의 실제 브로커 거래일을 보존하여 일자 변경 후에도 조회한다.

신규 진입 소유자는 **ProgramGarden**이다. Cloud가 명령을 원장에 선점하고
UNKNOWN을 먼저 기록한 뒤 PG에 1회 주문 권한을 반환한다. 응답 유실·재시작·
동일 command_id는 재주문하지 않는다. PG 주문 ACK도 로컬 큐에 보존한다.
ACK는 체결이 아니다. TC3의 CH01 체결과 REST 체결·실제 포지션을 대조한다.

보호 가격은 기존 `entry_risk`와 실제 체결 가격으로 계산한다. 모델 교체와
분리되며, 매수 보유는 LS 매도 코드 1, 매도 보유는 매수 코드 2로 청산한다.
기존 ProtectiveExecutor의 반대 방향 검사 오류와 변하는 재조회 ID에 의한
청산 명령 ID 재생성 문제도 수정했다. 보호 감독은 PG lease와 별개이다.

미체결 진입은 30초 경과 또는 entry STOP 후 취소한다. 청산 지정가가 5초 이상
미체결이면 실제 미체결을 재조회해 취소하고, 브로커 취소 확인 후에만 대체한다.
UNKNOWN 결과는 수동 브로커 대조 전까지 재전송하지 않는다. 소프트웨어 청산이며
브로커 상주 OCO/체결 보장을 주장하지 않는다. 최대 보유 시간은 확인된 체결의
수신·대조 시점을 기점으로 보수적으로 관리한다. 최종 flat도 브로커 조회로 확인한다.

## ProgramGarden

동일 프로젝트에 저장한다. 기존 30개 노드와 연구 흐름, DEMO credential 참조를
보존한다. 기존 단회 자동 STOP 연결만 명시 요청 분기로 바꾸었다.
기존 Stop 노드와 응답 검사는 남아 있다. 앱 Stop의 직접 HTTP hook은 미확인이다.
20초 시세 기반 heartbeat 중단 후 최대 45초 내 신규 진입 lease가 만료된다.
Cloud 보호 관리자는 계속 실행된다. 시세가 없으면 lease를 자동 부활시키지 않는다.

네이티브 계좌·미체결·계약·시세·주문 가능 수량·BUY/SELL 지정가 주문·실제 이벤트
노드를 연결한다. 주문 노드는 자신의 승인 IfNode에서만 진입한다.
주문 가능 수량은 네이티브 노드의 price 표현식에 대한 설치 SDK 형식 검증 문제를
피하기 위해 `/v1/broker/orderable`로 조회한다. 이 경로는 실제 o3106 호가의 진행과
CIDBQ01400의 수량·가격·계좌 범위를 확인한다. 가격이나 가능 수량을 임의 고정하지 않는다.
PG의 realtime→HTTP 직접 연결 금지에 맞춰 이벤트를 SQLite에 먼저 저장하고,
heartbeat 경로에서 20개씩 배치 전송한다. 성공 ACK 전 큐를 지우지 않는다.
CodeNode가 모델·패키지를 로딩한다고 가정하지 않는다.

## 배포와 별도 승인

`bash scripts/work15_apply_operational_wiring.sh`

새 서비스를 만들지 않는다. 기존 AI·시세 수신기 두 서비스만 설정 후 재시작하고,
연구 서비스 두 개는 보존한다. 이미 보호 중인 런타임의 재배포는 verified flat을
요구한다. 기존 배포가 보호 미연결 상태임을 확인한 첫 배포는 그 상태를 기록한다.
계좌 식별 설정이 없으면 기존 DEMO 계좌번호를 SSH에서 숨김 입력받아 해시만 저장한다.
계좌·OAuth를 새로 연결하는 절차가 아니다. API 인증은 기존 실행 프로세스에서 재사용한다.

배포는 `WORK15_ENTRY_DEPLOY_LOCK=1`을 유지한다. 서명 운영 승인 파일과 signing key를
생성하지 않는다. 별도 사용자 승인 후에만 로컬 `paper_release.py`의 엄격한 스키마에
맞는 운영 동의를 서명·배치하고 배포 잠금을 해제할 수 있다. 동의는 DEMO 계좌·모델
해시·프로젝트·1계약·진입 횟수 예산·유효기간·지속 보호 범위에 한정된다. 최초 canary의
`max_entry_commands`는 1이어야 한다. 승인 파일은 비공개 0600이고 HTTP로 만들 수 없다.

고정 신호 7개 필드는 유지한다. `RESEARCH_SIGNAL`은 주문 허가가 아니다.
명시적 서명 동의와 실제 브로커/시세/위험 조건이 모두 통과해야 `PAPER_ENTRY_READY`가
되며, 별도 1회 claim을 통과해야 PG 주문이 가능하다. 일반 연구·제어 API는 계속 false다.

알려진 INTERNAL_SERVICE_ERROR 복구도 fresh OVC·독립적인 broker-flat·미체결 없음·
UNKNOWN 없음·원장 무결성을 모두 요구한다. 다른 circuit 사유는 해제하지 않는다.

## 검증 상태의 한계

로컬 SDK 모델/모의 transport 검증과 실제 Cloud/LS 체결 검증은 구분한다.
ProgramGarden 동일 저장 버전 `a81f5ce1-8b24-4b59-b3e9-43df8e465d78`에서
76개 노드·77개 연결을 저장·재개방했다. 원본 노드 30개는 내용까지 보존했고,
기존 연결 29개 중 자동 STOP 1개만 명시 중지 분기로 대체했다. 앱 구성 오류 0개,
설치 버전 SDK의 76개 노드 형식 및 전체 WorkflowDefinition 검사를 확인했다.
실행 전 기존 DEMO 계좌 검증과 포지션 0·미체결 0은 앱에서 확인했다.
실행 화면 Error와 실행 서버 running 표시가 상충하여 실제 노드 실행 성공으로
처리하지 않았다. 앱 AI도 실행 기록 조회 도구가 없어 서버 오류 원문을 확인하지 못했다.
이 커밋 작성 시 VM 배포 결과, 실제 OVC 운영 분봉 수용, 실제 모델 추론 및 DEMO
주문·체결·청산은 아직 확인되지 않았다. 배포의 주문 전송은 0건이어야 한다.
원래 모델의 20일 자체 가격 문맥·5/15분 warmup 조건은 유지한다. 실제 과거 문맥이
부족하면 HOLD한다. 저장된 연구 예측을 현재 운영 신호로 복사하지 않는다.

## Shared-token deployment repair (after 1f59ef09f24b)

The operator confirmed the original `data/runtime/competition2026/work15_demo_token.json`
is absent. `SDKBrokerRuntime.connect()` consumes that file before constructing the
SDK session/journal; this explains why a missing shared token blocks TC and protector
startup. The tracked receiver systemd unit also has `ProtectHome=read-only` and
`ProtectSystem=strict`; the previous drop-in did not grant writes for token publication
or the OVC outbox. Effective VM behavior still requires the deployment result.

The repair uses one explicit absolute `WORK15_SHARED_DEMO_TOKEN_FILE` for both
existing services, under `data/runtime/competition2026/work15_receiver/`. Only this
private receiver directory gets receiver `ReadWritePaths`; the AI service gets its
existing competition runtime directory for the broker journal. Models/research files
are not rewritten. Both services keep their existing Linux user. The token is produced
only by the existing receiver's real OAuth callback, atomically mode 0600; no token,
app key, app secret or invented runtime credential is committed or printed. A usable
shared token is reused on reconnect. Expiry triggers the existing issuer, and the
existing SDK consumer refreshes/rebinds TC without a second entry worker or protector.
A failed partial SDK connection is closed before retry rather than reused as connected.

The receiver first tests write access inside its actual systemd mount namespace,
before issuing OAuth. Its startup event identifies the source path, shared-file path
and strict OVC policy. A missing token now has the specific
`SHARED_DEMO_TOKEN_FILE_MISSING` code and a non-secret path in broker status.
The deployer validates the effective shared path/policy and actual private token file,
then observes both OVC admission and broker reconciliation. Journal output is scoped
to this deployment, so old `CHART_READ_FAILED` records do not prove a current failure.
New chart failures retain fixed `HistoryError` classifications; chart disagreement
remains diagnostic and cannot waive OVC clock/contract/volume/continuity checks.

The existing PG project (76 nodes/77 edges), contest/account association, fixed signal
API and frozen model releases are unchanged. `ENTRY_DEPLOY_LOCK=1` and signed paper
consent requirements remain. Known INTERNAL_SERVICE_ERROR recovery still requires
fresh admitted MNQ observations and independently verified flat/no-unknown broker
state. HTTP 200, a TC subscription ACK and a running supervisor do not prove a fill
or successful protective exit. These remain NOT_TESTED until a separately authorized
DEMO order and real execution/exit evidence exist. PG lease expiry and model warmup
are separate blockers; this repair does not manufacture heartbeats or historical bars.
