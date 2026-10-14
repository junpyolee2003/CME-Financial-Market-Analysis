# 개발 전용 클라우드 운영·복구 지침

지원 환경은 Linux/Python 3.12/Node 22.12 이상이다. 아래 절차는 증권사 계좌 없이 가상 실행만 한다. 날짜가 바뀌어도 실제 주문은 활성화되지 않는다. 사용자 원문은 `USER_MISSION_2026-10-15.md`에 보존했다.

## 로컬·클라우드 개발 실행

```bash
python -m venv .venv-mnq
.venv-mnq/bin/python -m pip install -r requirements-mnq.txt
.venv-mnq/bin/python -m pip install 'pytest>=8,<9'
.venv-mnq/bin/python -m pytest tests/trading -q
```

기존 대시보드 API 전체 운영에는 기존 `requirements-dev.txt`도 설치한다. 새 관제 화면은 기존 Next.js `/trading`, API는 `/api/v1/trading/status`이다. API는 기본 localhost에 두며, 공개 배포 시 인증된 사설 네트워크/역방향 프록시가 필요하다. 관제 서버는 주문·활성화 엔드포인트를 제공하지 않는다.

입력은 아래 구조의 JSON 파일이다. 시간은 완료 봉의 **종료 시각 UTC**이다. 공급자가 봉 시작 시각을 제공한다면 검증된 어댑터에서 변환해야 하며, 수신시각을 체결시각으로 대체하지 않는다.

```json
{
  "identity": {
    "contract": "MNQZ26",
    "provider": "SYNTHETIC_QA_ONLY",
    "source_role": "SYNTHETIC_TEST_ONLY",
    "interval_minutes": 5,
    "retrieved_at_utc": "2026-10-01T00:05:00+00:00",
    "timestamp_basis": "BAR_CLOSE_UTC"
  },
  "bars": [
    {"close_time":"2026-10-01T00:05:00+00:00","open":30000,"high":30001,"low":29999,"close":30000,"volume":1}
  ]
}
```

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv-mnq/bin/python scripts/run_mnq_research.py \
  --synthetic-qa --output data/runtime/competition2026/research/synthetic_qa_report.json
.venv-mnq/bin/python -m services.trading.runner \
  --dataset data/runtime/competition2026/research/synthetic_qa_dataset.json \
  --state-dir data/runtime/competition2026 --watch
```

연구 CLI는 데이터 버전별 최종 평가 예약을 SQLite에 남긴다. 같은 자료의 최종 구간을 반복 최적화하는 실행은 거절한다. 이미 생성된 보고서를 읽거나 새 자료를 추가한다. 합성 QA 데이터로 실전 전략을 승인할 수 없다.

`--watch`는 입력 파일의 추가 완료 봉을 10초마다 읽는다. 브라우저와 독립적으로 실행되며, 과거 봉 재처리는 건너뛴다. `bars.sqlite3`, `paper.sqlite3`, `intents.sqlite3`, `status.json`, `owner.lock`은 모두 같은 영속 저장 경로에 둔다. 원본 파일을 바꿀 때는 임시 파일을 작성한 뒤 원자적으로 이름을 교체한다.

## Docker 준비

```bash
export MNQ_DATASET_PATH=/absolute/path/dataset.json
docker compose -f deploy/competition2026/compose.yaml up --build -d
docker compose -f deploy/competition2026/compose.yaml logs --tail=100
docker compose -f deploy/competition2026/compose.yaml stop
```

가상 엔진 컨테이너는 `network_mode: none`, 비루트 계정, 읽기 전용 파일 시스템, 영속 상태 볼륨을 사용한다. LS 키/비밀/계좌번호를 설정하지 않는다. Docker 데몬이 현재 Work 환경에 없어 이미지 빌드·컨테이너 시작은 **미검증**이다. 파일 작성과 Python 직접 실행을 검증한 배포 준비물이며, 클라우드 서버에 배포했다고 주장하지 않는다.

## ProgramGarden 별도 환경

```bash
python -m venv .venv-pg
.venv-pg/bin/python -m pip install -r requirements-programgarden.txt
.venv-pg/bin/python scripts/validate_mnq_programgarden.py
```

ProgramGarden의 yfinance 의존성과 기존 분석 환경의 yfinance 요구조건이 달라 **별도 환경**을 사용한다. 검증 버전은 programgarden 2.6.5 / core 2.6.2 / finance 2.0.2이다. 생성된 워크플로우는 StartNode → 기준전략 CodeNode → 선택·가상위험 CodeNode이며 브로커와 주문 노드, 자격증명이 없다. 대회 앱의 import/클라우드 권한은 별도 미검증이다.

## 중지·장애·복구

- 관제 `MNQ_CONTROL_TOKEN`은 32자 이상으로 별도 관리한다. LS 키와 무관한 개발 제어 토큰이다. 브라우저에서 저장하지 않고 중지 요청 후 입력을 비운다. 토큰을 코드·GitHub·보고서에 남기지 않는다.
- `POST /api/v1/trading/control/halt`는 `Authorization: Bearer <control token>`으로 인증한다. 가상 신규 진입과 미체결 주문을 중지하며 기존 가상 보호주문은 유지한다. 증권사 호출은 하지 않는다.
- UNKNOWN 주문, 포지션/주문 대사 실패, 보호주문 누락은 영속 중지로 남는다. UNKNOWN을 지우거나 재전송하지 않는다.
- 재시작은 같은 상태 경로를 사용한다. 중지 상태는 자동으로 해제하지 않는다. 검토 후 **새 가상 실험 저장소**에서 다시 시뮬레이션할 수 있으나 기존 감사기록을 덮어쓰지 않는다.
- 하루 1%, 거래당 0.25%, 전체 marked MDD 2%, 최대 1계약은 가상 테스트 기본 한도이다. 실제 대회 운용 한도로 승인되지 않았다. 갭 손실이 손절 예산을 넘어설 가능성은 그대로 기록한다.
- POSIX 파일 잠금은 같은 공유 볼륨에서 단일 프로세스를 보장한다. 다중 호스트/대회 계좌의 분산 fencing은 현재 미구현이며 실제 주문 활성화 전 별도 검증한다.

## 10월 19일 이후에도 잠금 유지

CME 권한, 정확한 대회 계좌, 공식 수수료·규정·거래 횟수 정의, 브로커 주문/보호주문 상태 전이, ProgramGarden 대회 앱, 단일 실행 주체, 실제 MNQ OOS 전략을 검증하고 사용자의 별도 승인을 받는다. 현재 `LockedCompetitionBroker`는 HTTP 전송을 갖고 있지 않으며 환경변수나 날짜만으로 잠금을 풀 수 없다. 증권사 주문 어댑터를 완성·검증하는 후속 개발이 필요하다. 실계좌 주문 경로는 언제나 금지한다.
