# W3 SQLite 원인 조사·수정 결과 — 2026-10-17

**코드·계측·새 실데이터 재생·장애 회귀는 실행했다. 과거 손상 원인은 미확정이며 G-INT3는 BLOCKED를 유지한다.** 별도의 신뢰할 영속 볼륨과 PostgreSQL 환경이 제공되지 않았고 현재 overlay의 유한 성공을 대체 영속 구조 인증으로 보고하지 않는다. 이번 작업은 저장소에만 집중했으며 신규 ML 학습·수익성 실험·ProgramGarden/클라우드 배포는 하지 않았다.

기준/시작 HEAD6356216a3a6425c4971c011a37f0c30e4e5c0156을 확인했다. [코드 823abc7](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/commit/823abc7f599c0c8a7ed547e978a79742607380f5)를 competition-mnq-2026에만 반영했다. 기존 NASDAQ100/gold/팀원 브랜치·동결 모델·세 원본 ZIP·실패 DB를 변경하지 않았다. 세 ZIP SHA와 모든 manifest 항목226/23/39를 검증하고 격리 추출했다. W3_INPUT_MANIFEST.json 참조.

## 독립 원인 조사

W1 실패:24,223,744바이트, rollback header1/1, 실제/헤더5,914페이지, 존재하지 않는 child 참조54개를 독립 재확인했다. 페이지 수 일치가 btree 무결성을 뜻하지 않는다. W2 실패:14,688,256바이트, WAL header2/2, 실제3,586/헤더3,613페이지,27페이지110,592바이트 부족을 재확인했다. W2는 sqlite_master 조회 자체가 실패하므로 재조사의 btree 참조 수는 null(미검증)이며 0개 정상으로 보고하지 않는다. 원래 W2 raw fallback 진단은 첨부 원본에 보존했다.

두 헤더는 writer3.53.1이다. 연결 생성·종료, BEGIN/commit/rollback·implicit checkpoint, 복사·압축·backup 시점 및 파일 변동을 검토했다. 실제 replay 중 원본/실패파일을 복사해 원장에 덮어쓰는 코드는 없다. 온라인 raw main-file copy 대신 SQLite backup API를 사용한다. 당시 I/O trace·저널이 없고 현재 ptrace도 EPERM이므로 어떤 syscall/프로세스가 옛 파일을 손상시켰는지는 증명하지 못했다. 현재 여유 공간·inode와 overlay 관측은 과거 원인 증거가 아니다.

원인 후보를 구분한다: 연결 누수와 과도한 close/checkpoint 노출은 소스에서 확인한 개선 대상이다. 정확한 원인·손상 재현/해결은 아니다. 현행 SQLite WAL-reset 관련 알려진 버그의 버전 범위도 두 파일과 맞지 않는다. 과거 손상 원인은 각각 UNDETERMINED다.

## 구현한 안전 변경

- OrderLedger의 다섯 연결과 W1 identity 검사 연결을 명시적으로 종료한다. 기존 commit/rollback/정책은 그대로 유지했다.
- 별도 W3 AuditedSQLite/InstrumentedRuntime: 연결 유지/직렬화, FULL, 자동 및 close-time checkpoint 중지, 관리된 writer·checkpoint guard, fork PID 차단, 정책 pins, 누락/손상/오류 시 FAIL CLOSED.
- hash-chain JSONL에 이벤트·tx ID·UTC·PID·owner/fence, before/after SQL(해시만, 파라미터 제외), commit/rollback, 파일·WAL·SHM·journal 크기, 직전 성공 이벤트, checkpoint·무결성·header/logical/실제 페이지 수를 기록한다. tx ID는 같은 PID로 재시작해도 audit sequence를 사용해 중복되지 않는다.
- 원장 헤더는 별도 프로세스로 읽는다. 고정100이벤트 및 종료 checkpoint에서 검사한다. SQLite managed API로 snapshot과 새 오프라인 QA 경로 restore를 검증한다. 원본 복구나 실제 원장 손실/E0 롤백은 승인하지 않는다.
- 재현 CLI·audit verifier·저장소 inventory·spawn-only checkpoint/손절/익절/commit/동시 쓰기 시험을 추가했다. 미승인 운영 경로를 이 새 연구 정책으로 자동 전환하지 않았다.

## 실행 결과

실제 새 replay 및 각 source·model·core·forecast·snapshot·audit 해시, 페이지 검사/복원 상태, 성공·실패 횟수는 W3_PERSISTENT_REPLAY_RECEIPT.json에 최종 기록한다. 기존 W1/W2 성공이나 과거 tmpfs는 새 성공 수에 넣지 않는다. 실행당2,325판단·27,900저장 모델 예측·11,625후보·NO_TRADE/0qty/0orders/0fills, 신규학습0을 검증한다. core5205eea4e7981583399cf2fbaacca97b6881b6610243d559691a94bbe594cd57 및 forecastdf33ee7150e5f897d74a6a94023cda89a6d7de423941601bbebdcfaf7f0bd1d9를 강제한다.

W2의58실제 kill sites/58recover와 추가15오류를 다시 실행했다. W3는 checkpoint 전후2개, Hard Stop/TP/intent의 commit 전후6개, 두 spawn writer의200갱신1개를 실제 실행했다. 후속 원장과 마지막 정상 snapshot 차이, E0/UNKNOWN/부분체결/C+/fence와 검토 잠금을 확인했다. SYNTHETIC_QA이며 실제 주문이나 모델 승인이 아니다. 개발 중 harness API/lease/새 상태-key 삽입 오류는 수정 후 새 출력 경로에서 검증했고, 이 오류를 저장소 손상 재현으로 집계하지 않았다. 테스트를 삭제·skip하지 않았다.

최종 CI와 정확한 테스트 수는 W3_TEST_CI.json에 기록한다. 같은 source의 원격 전체 회귀로 불변성과 저장소·리스크 회귀를 검증한다. source manifest와 작은 결과만 Git에 올리고 전체 감사 로그·snapshot·격리 분석 파일은 별도 패키지로 제공한다.

## G-INT3와 다음 우선순위

G-INT3 BLOCKED: 옛 손상 경로를 재현·해결하지 못했고 검증된 별도 영속 저장 구조도 없다. 현재 overlay에서 새 재생이 세 번 성공해도 이 조건은 자동 해제되지 않는다. 24시간 운영 안정성·호스트 재부팅/전원차단·다중 호스트 내구성은 검증하지 않았다. 원인 추적 가능한 호스트 권한과 durable volume을 확보한 다음 동일 계측·실제 반복재생·장애·backup/restore를 검증한다. 실패 원장/검토 marker는 보존하며 초기화·무조건 자동 복구/재시도하지 않는다.

운영 모델/전략 승인0, execution_permitted=false, 실계좌·LS DEMO 계좌 접근0, 외부 주문/취소/정정/청산0, 유료 자원0이다. MNQ ONLY, Hard Stop/TP, -6% SOFT_PAUSE/-10% HARD_LOCKOUT·E0, 대사·UNKNOWN·C+ 보호와10월19일 자동활성화 금지를 유지한다. Axis2 수익성 연구는 이번 W3에서 수행하지 않으며 별도 후속 Work다.

## 진척도

Axis1: 기존 매크로/NQ/대시보드 공학70% 유지, 새 PIT/NQ/Forward 증거 없음. Axis2: 핵심 연구엔진 S2 85%, 독립OOS/승인 S5 5%, 승인 전략0 유지. Axis3: 가상 리스크/실행 S4 80%, 플랫폼 준비 S6 45%, 실제 영속성 BLOCKED. 단일 숫자로 수익성/실전 준비를 표시하지 않는다.

S0~S6=70/80/85/20/80/5/45, 가중치15/15/20/15/15/10/10 →59.5%(약60%) 유지. 이번 안전 코드·검증 증거는 늘었으나 손상 원인/검증된 저장소 미해결이므로 단계 점수를 임의로 올리지 않았다.

[저장소 비교](W3_DURABLE_STORAGE_COMPARISON.md) · [장애 결과](W3_FAILURE_INJECTION_RESULTS.json) · [새 재생](W3_PERSISTENT_REPLAY_RECEIPT.json) · [CI](W3_TEST_CI.json) · [인계](W3_WORK_HANDOFF.md).

## 최종 실제 실행 횟수

| 경로 | 새 전체 성공 | 새 전체 실패 | 복원/해시/페이지 검사 |
|---|---:|---:|---|
| W3 연결 유지·workspace(순차 새 원장3개) | 3 | 0 | 실행당2,325행·27,900추론·11,625후보,24checkpoint,backup/restore·audit일치 |
| W2 연결 수명+W3 계측/guard 대조 | 1 | 0 | 동일 입력·핵심 해시·복원 상태 일치 |
| 새 tmpfs 휘발성 대조 | 1 | 0 | 성공이나 영속성 수에서 제외 |
| 독립적·신뢰할 별도 영속 볼륨 | 0 | 0 | 미제공·미검증 |

W3 연결 유지3회만 요구된 새 반복 수로 계산한다. 과거 W2 성공과 과거 tmpfs는 제외했다. 같은2,325개 역사적 시점을 반복했으며 새 독립 관측은0이다. 5개 전체 계산의 hash-chain 감사 로그는 각각307,039~307,041개 record, 닫히지 않은 transaction0, 관측된 main-size 감소0, checkpoint24개/실행이다. SQL/commit 반환과 stat 관측이며 모든 OS 쓰기 syscall의 성공을 직접 증명한 것은 아니다.

최초 새 실행의 bootstrap은 작업 중 legacy OrderLedger close 수정 이전이었다. W3 연결/체크포인트 정책·동결 모델/입력 계약은 같고, 이후 PID 재사용 tx-ID 보강은 새 로그에서 동작이 같다. 최종 소스 스냅샷과 CI SHA는 별도로 기록하며 모든 실행을 사전에 최종 커밋에 동결했다고 주장하지 않는다.

코드823abc7의 CI39008681268은 4개 job 모두SUCCESS: trading529+Stage1 26=555,backend245,Next66/type/build,Chromium8,PG64. 신규 W3 Python13 및 W3 spawn fault9cases 통과. 로컬 전체554는 마지막 추가 테스트 전 수치이며 최종13 focused와 원격555를 구분했다. 신규 전략/PG 기능을 개발한 것은 없고 기존 회귀만 실행했다.

납품 패키지 `CME_W3_SQLite_Persistence_2026-10-17.zip`: 110,101,926바이트/60항목, SHA256 `21d00d483827d447872687f82046883c21020126ccc53f40a86259e161afc753`. 전체 감사 로그·새 snapshot·실패 분석 사본·재현 명세를 포함하며 manifest 전 항목을 검증했다. Git에는 작은 코드·문서·receipt만 저장했다. [패키지 식별](W3_PACKAGE.json).

세 연결 유지 실행의 paper_state/paper_orders/bplus_fills/bplus_consumed 의미 상태 해시도 모두 `a16f4790a9a49ad37c7f23c3be655e5cb5d6f89fc89048d7cd30ace10ee6459c`로 일치한다. 실행 시간 계측은 실행 간 의미 비교에서 제외하지만, 각 backup/restore 전체 테이블 비교에는 포함해 정확히 보존됐음을 검증했다.
