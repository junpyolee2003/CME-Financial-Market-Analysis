# Work10 — 통합 연구 전략과 ProgramGarden 이관

기준 HEAD `375ab60a0e8a1850934ac106981cc63cb00808b5`, 브랜치 `axis-s0-s5-evidence-hardening-20261017`, Draft PR #4를 유지한다. 시작 시 해당 HEAD와 CI4/4를 확인했다. 최종 Work10 SHA·CI run은 PR #4의 현재 설명과 head checks에 기록한다. 병합하지 않는다.

## 실제 완성한 소프트웨어

`services/trading/bplus/strategy/engine.py`의 `Strategy.step()`이 실제 기술 후보→선택 뉴스→선택 ML→리스크→기존 BPlusFakeBroker→영속 상태·결정을 실행한다. HTTP 준비 상태만 반환하는 래퍼가 아니다. 새 Work10 정책/원장이고 Work8 동결 평가와 별개다.

기존 후보가 반대 방향이면 HOLD, 방향·보호 기준이 모두 일치한 확인 후보만 결합한다. 기존 W1 확인 횟수를 재사용하며 다수결·가중치·수익 목표로 후보를 고르지 않는다. 가용한 뉴스·모델이 반대면 HOLD, 뉴스 부재/오류와 추론 실패는 명시적 가격 단독 연구 폴백이다. 동일 봉의 결정은 불변이고 수정 입력은 HOLD다. 결정/신호 생성·데이터 수신·사용 가용 시각을 분리했다.

`models.py`는 기존 엄격한 `core_predict`, 원본 기술/CFA 특징 정의, 동결 transform 순서·median·clip·scale·mask를 사용한다. 실제 저장된 LightGBM/XGBoost JSON 두 종류를 로드·추론했다. 포함 모델은 기존 합성 SDK fixture이고 운영 기본 모델은 없다. SDK 시나리오의 LightGBM 추론6회는 모델 기능 증거이며 성능/최고 모델 선정 증거가 아니다. 새 승인 모델/전략은0개다.

`FLAT→ENTRY_PENDING→HOLDING→EXIT_PENDING→FLAT` 상태를 한 SQLite 트랜잭션으로 기록한다. 최대1계약, 기존 .001 위험 예산·스트레스 사이징·ATR1.5 손절/ATR3 목표·15분 신호 만료·보유15분 후 다음 가용 시가 청산을 사용한다. 기존 stop-first/OCO·계좌/세션 손실 제한·미확인 주문/포지션/보호 실패 차단을 재사용했다. 보유 중 새 진입은 금지하며 청산 봉에서 재진입하지 않는다. 아직 미체결인 주문은 새 상충 컨텍스트에서 취소하고 이미 지난 체결을 소급 취소하지 않는다. POSIX/Windows 단일 writer와 원장 seal, 동일 입력 재호출, 실제 객체 종료·재생성 복구를 구현·검증했다.

## 이관 전 기능 완성도

아래는 이번 요청의 **로컬 연구용 hybrid 소프트웨어 범위**에 대한 완료 항목이다. 공식 게이트를 추가하거나 성능/호스팅 실증을 이 분모에서 제외해 승인한 것이 아니다.

| 기능 항목 | 상태 | 근거 |
|---|---|---|
| 가격 후보 확인·충돌 해결 | 완료·시험 | consensus 단위 시험, 실제 후보 SDK 실행 |
| 뉴스 결합·가용 시각·격리 | 완료·시험 | 정상/오류/미래/반대 방향 시험 |
| 특징 스키마·순서·결측·시각 | 완료·시험 | 두 아티팩트의 원본 추론 일치 시험 |
| 아티팩트 로드·결정적 추론·교체 | 완료·시험 | hash 검증, 2종 load, SDK 추론6회 |
| 공개 step/HTTP·결정 사유 | 완료·시험 | 실제 SDK HTTPRequestNode→CodeNode |
| 1계약 포지션·손절/목표/시간 청산 | 완료·시험 | 단위 시험 및 전체 상태 흐름 |
| 원자적 저장·중복·무결성·복구 | 완료·시험 | 원장 손상/중복/재시작 시험 |
| SDK 워크플로·입출력 스키마 | 완료·시험 | SDK2.6.5/core2.6.2/finance2.0.2 |
| LS/Gold 포트·환경·의존성·모델 패키지 | 완료 | readonly 연결과 버전·MANIFEST 제공 |
| 독립 폴더 실행·Windows 이관/재시작 절차 | 완료·실행 | ZIP175개 내용 hash 검증, standalone6단계 |

**10/10 = 기능 완성도100%.** 독립 Forward 성능·실제 데스크톱/호스팅 환경·외부 주문 허가는 별도이며 미승인 상태다. 실제 Windows 전체 실행은 이 환경에서 수행하지 않았고 Windows lock 분기는 mock 시험했다. 독립 폴더 실행은 설치된 동일 Python 의존성을 사용했으며 새 가상환경 pip 설치를 수행했다고 주장하지 않는다.

## 실행 증거와 패키지

- 신규 핵심 테스트11개 통과. 이 중 전체 SDK 시나리오는1개이며 합성 봉6개를 사용했다. 전체 Trading 회귀911개 통과 후 최종 핵심11개를 다시 확인했다. `test_results.json`, `new_tests.xml`에 명령·수치·hash를 기록했다.
- `receipt.json`, `sdk_decisions.json`: 실제 SDK HTTP/CodeNode 실행, HOLD→SHORT→HOLD 흐름, FLAT/ENTRY_PENDING/HOLDING/EXIT_PENDING/FLAT, 재시작·중복 확인, 모델 추론6회. 계좌 요청0, 외부 주문0.
- `portable_receipt.json`: ZIP을 저장소 밖에 풀어 같은6단계 replay를 실행했다. 원본 폴더 import에 의존하지 않는다.
- `deploy/competition2026/work10/`: workflow, 예제/스키마, 두 JSON 모델·manifest, 의존성, 환경변수 템플릿, 합성 시나리오, README. `scripts.validate_work10_strategy`가 코드 전체와 함께 자체 완결 ZIP을 생성한다. CI의 ProgramGarden artifact에도 ZIP을 보존한다.
- 로컬 전달 ZIP SHA256: `4e0d04527b95f2e7d38009c12d14b73b5cf5e4e2cffda23c64797ed7559fd9b8`. ZIP timestamp 때문에 재빌드 byte hash는 달라질 수 있다. 내부 MANIFEST로 코드/모델 내용을 검증한다.

설치·데스크톱 Import·serve/follow·Gold/Forward readonly 포트·warmup·상태 복구·모델 교체 명령은 [TRANSFER.md](TRANSFER.md)를 따른다. ZIP에는 README와 Python 소스가 들어 있다. 기본 workflow에는 local capability placeholder만 있으며 개인 workflow는 로컬에서 생성한다.

## 외부 상태와 공식 대시보드

| 구분 | 상태 | 남은 범위 |
|---|---|---|
| 이번 기능 개발·합성 SDK·standalone | PASS_TESTED | 요청한 로컬 기능 미완료0 |
| 실제 ProgramGarden 데스크톱/클라우드 | 미실증·외부 환경 | 로컬 sidecar HTTP·CodeNode 허용·영속 저장 확인 |
| 실제 가격/뉴스·독립 Forward 성능 | 이번 Work 수집0·미승인 | 기존 자동 연결로 별도 관측/독립 평가 |
| 사용자 Gold40건·동결 SQLite | 사용자 보고 유지 | 직접 접근/수정하지 않음 |
| 24시간 장기 시험 | 완료 증거 없음·미검증 | 기능 완료의 필수 조건으로 재도입하지 않음 |
| 외부 주문·계좌·유료 서버·병합 | 수행0 | 권한 false 유지 |

| 공식 지표 | 유지 값 | 남은 증거 |
|---|---:|---|
| 개정 수용 | 23/25 =22 PASS_TESTED+1 ACCEPTED_BY_POLICY | 신규 승격0, 외부 차단2 |
| 역사적 수용 | 18/25 | 보존 |
| S0/S1/S2/S3/S4 | 80/100/100/80/100% | 기존 증거 기준 유지 |
| S5 | 20% | 실제 독립 Forward 성능 |
| S6 | 45% | 실제 운영환경 실증/허용 범위 |
| Axis1/Axis2/Axis3 | 80/85.33/45% | 기존 증거 기준 유지 |

11개 Forward PIN 파일을 포함한19개 관련 파일/원장의 Git blob가 기준 HEAD와 동일하다(`preserved_files.json`). 기존 수용 결과와 동결 평가를 수정하지 않았다. 사용자 Windows 폴더·Gold 프로세스·개인 SQLite는 접근하지 않았다. `paper.py` 변경은 재사용 FakeBroker의 Windows 소유권 lock 호환성으로 한정된다.

## 다음 Work 시작점

1. PR #4 최신 HEAD·checks와 이 인계를 확인하고 위 단위/SDK 감사 작업을 반복하지 않는다.
2. 사용자는 ZIP의 README대로 합성 SDK 데모를 실행하고 별도 전략 DB로 sidecar를 시작한다. 기존 Forward/Gold를 이용하려면 readonly 포트를 선택한다.
3. 실제 데스크톱에서 private workflow Import/CodeNode/local HTTP를 확인한다. 클라우드 localhost를 사용자 PC로 간주하지 않는다. 지원이 확인되지 않은 Python worker/SQLite/Telegram 세션을 배포했다고 주장하지 않는다.
4. 성능 검증은 기존 동결 원장·정책으로 별도 진행한다. 새 Work10 연구 상태를 독립 OOS 또는 승인 전략으로 재표시하지 않는다.
