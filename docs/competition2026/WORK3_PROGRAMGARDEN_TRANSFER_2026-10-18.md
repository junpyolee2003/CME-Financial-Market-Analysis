# 10/18 Work3 ProgramGarden 오프라인 이관·복구 절차

코드 `7b033fe190ec8fe959b3fbb646ba1796148c015c` 및 이를 포함하는 문서 전달 HEAD를 사용한다. Draft PR #4, 브랜치 `axis-s0-s5-evidence-hardening-20261017`. 배포/계좌 접근/실제·DEMO 주문을 실행하는 절차가 아니다. 실제 Windows desktop import, WSL2 ext4, 24h, 클라우드는 아직 NOT_RUN/BLOCKED다.

## 1. 별도 데이터 패키지 검증

패키지 identity는 `work3/package_identity.json`에 있다. ZIP SHA를 대조한 뒤 새 디렉터리로 압축 해제하고 `MANIFEST.json`의 모든 파일 SHA256/bytes를 검증한다. 원본 ZIP은 `inputs/LS_NQ_MNQ_sanitized_evidence.zip`, 기존 31,809행 읽기 전용 release 최소 파일은 `inputs/stage1/`, 새 파생 데이터는 `integration/`이다. .env, LS 키/토큰, 계좌, Telegram session, Gold 본문이 들어 있지 않다. 기존 실패 DB 및 원본 모델은 교체하지 않는다.

WSL shell에서 실행한다. Python3.12, 새 가상환경, 필요한 패키지는 기존 requirements를 사용한다. `CME_WORK3_DATA`는 압축 해제한 데이터 경로로 직접 설정한다. Windows NTFS `/mnt/c`는 데이터 읽기용으로만 사용할 수 있으며 목표 SQLite 영속 저장소로 인증하지 않는다.

```bash
git switch axis-s0-s5-evidence-hardening-20261017
git rev-parse HEAD
python3.12 -m venv .venv-work3
.venv-work3/bin/python -m pip install -r requirements-mnq.txt -r requirements-stage1.txt
python3.12 -m venv .venv-work3-pg
.venv-work3-pg/bin/python -m pip install -r requirements-programgarden.txt
export CME_WORK3_DATA=/absolute/path/to/extracted/data
.venv-work3/bin/python -m pytest -q tests/trading/bplus/test_work3_market.py tests/trading/bplus/test_work3_macro_host.py tests/trading/bplus/test_work3_runtime_news.py tests/trading/bplus/test_work3_sessions.py
```

## 2. 실제 데이터 연결 재현: 신규 경로만 생성

```bash
.venv-work3/bin/python scripts/run_work3_data_integration.py --zip "$CME_WORK3_DATA/inputs/LS_NQ_MNQ_sanitized_evidence.zip" --stage1-release "$CME_WORK3_DATA/inputs/stage1" --out "$CME_WORK3_DATA/reproduced-integration"
.venv-work3/bin/python scripts/run_work3_fake_engine.py --zip "$CME_WORK3_DATA/inputs/LS_NQ_MNQ_sanitized_evidence.zip" --out "$CME_WORK3_DATA/reproduced-fake"
.venv-work3-pg/bin/python scripts/validate_work3_programgarden.py --zip "$CME_WORK3_DATA/inputs/LS_NQ_MNQ_sanitized_evidence.zip" --out "$CME_WORK3_DATA/reproduced-pg.json" --workflow-out "$CME_WORK3_DATA/reproduced-workflows"
```

기대 결과: 연구 32,169행, 가설 NQ 대응 1,694개, strict NQ 0셀, 입력 게이트 360회 NO_TRADE, 기존 엔진 72회 NO_TRADE, 주문/체결0, E0=100,000, snapshot_state_equal=true. 출력 식별 해시는 `ce17321ccad7d21be87d1227c806a4f41d3d0ba267c5535d38f0b118f57132a1`이다. 의존성 버전 차이로 gzip/CSV 표현이 달라지면 버전과 차이를 기록하고 동일하다고 보고하지 않는다.

## 3. ProgramGarden 데스크톱

패키지 `pg-workflows/work3_locked_gate_0.json`, `_180.json`, `_359.json`은 SDK2.6.5에서 각각 실행·검증한 StartNode→CodeNode JSON이다. 각 workflow의 `credentials=[]`, 브로커 node0을 확인하고 데스크톱의 로컬/offline import 및 단발 실행으로 비교한다. 출력은 `strategy=NO_TRADE`, `quantity=0` 및 기록된 gate hash여야 한다. import UI/버전/코드 허용 정책이 다르면 실패 로그를 남기고 자동수정·권한 우회를 하지 않는다. 실제 desktop 성공 영수증을 별도로 생성하기 전에는 SDK PASS만 유지한다.

Python+ProgramGarden localhost 연결은 기존 버전 계약을 유지하며, 다음 기존 회귀로 검증한다. 외부 주소나 브로커 credential을 추가하지 않는다.

```bash
.venv-work3-pg/bin/python scripts/validate_w3_hybrid.py
```

## 4. 실제 WSL2 ext4 장애·장기 검증

WSL 내부의 실제 ext4 홈 아래 **새 QA 전용 디렉터리**를 준비한다. 기존 운영 원장/실패 DB에 실행하지 않는다. `findmnt`의 ext4와 Microsoft WSL kernel을 확인한다. 아래 실행기는 사전검사 후 새 디렉터리에서 기존 W2 58 kill-site+15 오류, W3 9 fault, 실제 측정 soak를 순서대로 수행한다. 24시간보다 짧은 종료는 24h PASS가 아니다. 과거 SQLite 근본 원인 해결이나 G_INT3 해제도 자동 부여하지 않는다.

```bash
mkdir -p "$HOME/cme-work3-offline-qa"
.venv-work3/bin/python scripts/work3_host_acceptance.py --target "$HOME/cme-work3-offline-qa" --seconds 86400 --interval 60 --out "$HOME/work3-host-receipt.json"
```

컨테이너/overlay/NTFS이면 `BLOCKED_TARGET_NOT_AVAILABLE`, DB0회/실제soak0초가 정상이다. 실제 목표 호스트에서도 장애 시험이 실패하면 `failure.json`과 원장·WAL·SHM·감사를 보존한다. 프로세스를 멈출 필요가 있으면 생성된 `work2_soak_*/STOP` 파일로 요청하고, `STOPPED`와 실제 경과시간을 그대로 기록한다. 미완료 파일/정상 스냅샷 간 차이를 초기화해서 지우지 않는다.

## 5. 복구·차단 상태 확인

`fake-engine/snapshot.sqlite3.manifest.json`의 해시를 확인한다. 스냅샷은 SQLite backup API로 committed WAL까지 포함한 QA 사본이다. main DB만 복사해서 live 원장을 대체하지 않는다. 재현 실행기는 새 `restored.sqlite3`에서 integrity/quick_check와 계좌 위험 상태 동등성을 확인한다. 복구 뒤에도 execution=false, 승인0, E0/UNKNOWN/fencing/C+ 잠금을 유지한다. 손상·해시 불일치·UNKNOWN·오래된 fence이면 FAIL CLOSED; 자동 초기화/거래 재개 없음.

## 6. 미확보 외부 입력

공식 공개 문서를 새로 수신·감사하려면 아래 명령을 새 경로에서 실행한다. 실제 수신시각과 응답 해시는 새 영수증으로 기록되며 과거 최초 수신이 되지 않는다. 패키지에는 CME 전체 HTML/PDF를 재배포하지 않고 URL·본문 해시·범위 감사만 담았다. BLS/Fed 정부 공개 원문은 parser 재현용으로 포함했다.

```bash
.venv-work3/bin/python scripts/capture_work3_official_evidence.py --out "$CME_WORK3_DATA/new-official-receipts"
.venv-work3/bin/python scripts/audit_work3_macro_vintages.py --official "$CME_WORK3_DATA/new-official-receipts" --out "$CME_WORK3_DATA/new-macro-audit.json"
.venv-work3/bin/python scripts/audit_work3_sessions.py --official "$CME_WORK3_DATA/new-official-receipts" --zip "$CME_WORK3_DATA/inputs/LS_NQ_MNQ_sanitized_evidence.zip" --out "$CME_WORK3_DATA/new-session-audit.json"
```

Gold 자료가 허가된 형태로 제공될 때만 기존 read-only export 계약으로 실행한다. 키·세션·DB 접속정보는 이관하지 않는다. 실제 Gold 자료가 없으면 같은 명령에서 해당 옵션을 생략해 명시적 차단 영수증을 생성한다.

```bash
.venv-work3/bin/python scripts/run_work3_news.py --zip "$CME_WORK3_DATA/inputs/LS_NQ_MNQ_sanitized_evidence.zip" --asof ACTUAL_OFFSET_AWARE_UTC --events-json /authorized/path/events.json --out "$CME_WORK3_DATA/new-news-audit"
```

위 `ACTUAL_OFFSET_AWARE_UTC`는 실제 분석시각으로 치환한다. 뉴스 source receivedAt은 과거 발표시각으로 덮어쓰지 않는다. 새 뉴스가 Oct16 MNQ 360분과 겹치지 않으면 반응 결측이 올바른 결과다. LS 공식 시계 정의·제품/날짜 세션·과거 매크로 수신 근거가 도착해도 별도 증거 감사를 거쳐야 한다. cloud coupon 미제공 상태 `CLOUD_HOSTING_PENDING_COUPON`, 실제 cloud 배포0. 10/19 자동 활성화 금지.
