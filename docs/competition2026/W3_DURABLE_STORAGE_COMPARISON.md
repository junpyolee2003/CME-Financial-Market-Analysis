# W3 저장소 대조 — 2026-10-17

**새로운 검증된 독립 영속 볼륨은 확보되지 않았다.** `/tmp`와 workspace는 동일 overlayfs/device27이다. `/dev/shm`은 tmpfs/device26이며 휘발성 대조로만 사용한다. 미마운트 block device를 임의 포맷·마운트하지 않았고 외부 서비스/클라우드/계좌를 조회하거나 생성하지 않았다.

| 실험 | 실제 실행 | 해석 |
|---|---|---|
| A0 현재 overlay, W2 연결/transaction 수명 | 계측된 새 전체 MNQ replay, 완료 후 backup/restore | 현재 환경의 유한 관측. 과거 손상 원인 재현 아님 |
| A1–A3 현재 overlay, W3 연결 유지/명시적 checkpoint | 서로 다른 새 원장으로 순차 전체 replay 목표, receipt에 최종 횟수 기록 | 같은 FS의 새 실험; 신뢰할 별도 영속 볼륨으로 승격하지 않음 |
| B 별도 영속 volume/FS | BLOCKED_NO_SEPARATE_VOLUME_PROVIDED | `/tmp`를 별도 저장소로 계산하지 않음 |
| C tmpfs, 같은 모델·W3 정책 | 새 전체 replay 대조, receipt에 실제 결과 기록 | 휘발성, 영속 재생 성공 수에 합산하지 않음 |
| D PostgreSQL | BLOCKED_NO_LOCAL_POSTGRES_OR_CONTAINER | postgres/initdb/pg_ctl/psql/docker/podman 없음. 대체 DB를 선택·설계했다는 이유로 완료 처리하지 않음 |

SQLite runtime/source_id/compile flags, mount/device, 공간·inode, 실행 가능한 저장소 도구는 W3_STORAGE_INVENTORY.json에 기록했다. 실제 실행은 SQLite3.53.1이다. mount와 성공한 fsync 반환만으로 하드웨어·호스트 재부팅 내구성을 인증할 수 없다. 실제 I/O syscall tracing은 현재도 ptrace EPERM이며 기록0, 우회하지 않았다. Python 로그는 SQL 요청/commit 반환·stat 관측이고 OS의 모든 pwrite/fsync를 직접 계측한 것이 아니다.

## 정책 차이

W1은 FakeBroker의 명시적 BEGIN IMMEDIATE/commit/rollback/close를 사용했다. OrderLedger 및 W1 identity의 SQLite context manager는 close를 보장하지 않아 명시적 closing으로 수정했다. 연결 누수 경로는 소스와 추적 테스트로 확인했지만 그것이 두 손상의 원인이라는 증거는 없다.

W2는 연결별 WAL/FULL과 매 transaction 후 close, mode=rw·integrity·검토 마커를 사용했다. W3 연구 런타임은 프로세스당 한 연결을 RLock으로 직렬화하고, SQLite NO_CKPT_ON_CLOSE와 wal_autocheckpoint=0을 설정해 암묵적 close 체크포인트를 제거한다. 관리된 모든 writer/checkpoint는 별도 flock guard를 따른다. 모델 callback은 transaction 밖에 있어 보호 tick을 기다리게 하지 않는다. source/model/E0/role/월물 정책과 별도 W3 정책 pins를 유지하며 기존 DB는 자동 이관하지 않는다.

100개 성공 이벤트마다 및 종료 시 TRUNCATE checkpoint·integrity를 실행한다. checkpoint 반환과 header/실제/logical 페이지 수를 함께 검증한다. WAL에 아직 페이지가 있는 동안 main 파일의 크기가 logical page 수보다 작다는 이유만으로 손상이라고 판정하지 않는다. 정상 완료한 checkpoint에서만 일치 조건을 검사한다. 원장 헤더는 자식 프로세스에서 읽어 writer PID의 raw file close가 SQLite 잠금을 해제할 위험을 피한다.

SQLite 공식 문서는 raw descriptor close의 POSIX 잠금 위험과 마지막 연결 종료의 WAL 정리를 설명한다. 이는 계측과 정책 선택의 근거이지 과거 원인 인증이 아니다. 문서의 WAL-reset 버그는 3.51.2까지의 버전이 대상이고 3.51.3 이후 수정됐다. 두 실패 헤더/현재 runtime은3.53.1이므로 해당 알려진 버그를 원인으로 단정하지 않는다.

출처(2026-10-17 확인): https://www.sqlite.org/howtocorrupt.html , https://www.sqlite.org/wal.html . 기존 실패의 당시 WAL/journal/syscall/host 기록이 부족하므로 두 원인은 각각 UNDETERMINED다.

계측은 각 기록 fsync와 flock guard로 실행 타이밍을 바꾼다. A0도 원래 W2 binary 그대로가 아니라 W2의 연결 수명을 유지한 계측/guard 대조다. A0와 A1 모두 성공했다는 결과로 close 정책 변경이 과거 원인을 제거했다고 주장할 수 없다. 실제 수정 소스는 CI 커밋으로 추적하며 모델·입력·출력 핵심 계약은 동일하다.
