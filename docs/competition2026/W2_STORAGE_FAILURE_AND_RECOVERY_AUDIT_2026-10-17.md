# W2 SQLite 영속성·장애 복구 감사 — 2026-10-17

판정: **로컬 유한 장애 시험 PASS / G-INT3 BLOCKED_RECURRENT_SQLITE_CORRUPTION**. 원본 W1 손상 원인은 UNDETERMINED다. 실패 DB를 수리하거나 다시 실행하지 않았다.

## 실제 손상 증거

실패 원본 SHA256 `2883d11ecbcd6a3f3f9215365de1d1f268ab35b9ae4b895005f8767fabfa8546` 유지. 24,223,744바이트, 실제·헤더 페이지 수 5,914가 일치하지만 루트 btree 조사에서 범위 밖 자식 참조 54개(최대 6,054)를 확인했다. 실패 DB 헤더 read/write version은 1(rollback journal)이다. 후속 정상 A/B DB는 무결성·페이지 경계 검사를 통과했다. 현재 overlayfs 관측은 과거 손상의 원인 증거가 아니다. 당시 WAL·저널·시스템 호출·I/O 오류·용량 기록이 없어 특정 결함을 원인으로 인증할 수 없다.

## 구현된 방어

SafeSQLite는 기존 파일 `mode=rw`, 명시적 연결 닫기, BEGIN IMMEDIATE/commit/rollback, WAL 또는 DELETE 고정, synchronous=FULL, busy timeout, foreign keys와 시작 무결성 검사를 사용한다. SQL 오류는 검토 마커와 owner 메모리 latch로 중단한다. SQLITE_BUSY도 timeout 뒤 자동 재시도하지 않으므로 가용성 제한이 있다. 누락·교체·빈 파일·손상 시 새 DB/E0를 자동 생성하지 않는다. 원본 W1 DB를 자동 이관하지 않는다.

모델·소스·정책·역할·MNQ 월물·E0·journal 정책 pins는 이관 전에 검증되며 변경 불가다. lease/fence는 같은 로컬 SQLite를 공유하는 프로세스 사이에서만 보장된다. 저장소 분리·다중 호스트를 인증하지 않는다. 느린 모델 콜백 전후와 RPC 요청 intent/result 저장에서 stale owner를 차단한다.

SQLite backup API로 committed WAL까지 일관되게 저장하고 해시·무결성을 검증한다. 복원은 검토가 명시된 새 오프라인 QA 경로로만 허용한다. 기존 DB·orphan -wal/-shm/-journal·검토 마커에 덮어쓰지 않는다. 실제 운영 상태·손실·E0를 과거 스냅샷으로 되돌리는 승인은 없다.

## 실행 결과

| 구분 | 결과 | 증거 범위 |
|---|---:|---|
| 실제 process death 지점 | 58/58 PASS | before/after mutating SQL·commit |
| 종료·재시작 복구 반복 | 58회 | 위 58지점과 동일한 반복, 합산하지 않음 |
| 독립 operation family | 6개 | receiver8, model10, intent10, partial10, stop10, TP10 |
| 추가 오류·상태 보존 | 15/15 PASS | READONLY·FULL·UNKNOWN·E0·C+·WAL snapshot |
| 같은 snapshot 추가 reopen | 20회 PASS | 별도 snapshot 시험; 24시간 soak 아님 |
| storage pytest | 22 PASS | 실제 원본·계좌와 분리된 QA |

SQLITE_READONLY는 실제 read-only URI 오류다. SQLITE_FULL은 SQLite page quota 고갈이며 OS ENOSPC 발생으로 주장하지 않는다. path disappearance는 로컬 파일 손실 시험으로 네트워크 partition이 아니다. simulated SQL trigger 오류는 시뮬레이션으로 구분했다. crash matrix v1/v2는 개발 중 harness 기록이며 최종 승인은 final_qa/v3(58지점)만 사용한다.

[w2_crash_matrix.json](w2_crash_matrix.json), [오류 결과](w2_storage_errors.json), [원본 진단](w2_storage_diagnostics.json). 58개 정상 원자 복구는 과거 손상 재현이나 실제 호스트 24시간 안정성 인증이 아니다. 이 단기 시험만으로 G-INT3를 승인하지 않는다. 아래 실제 재발 결과를 우선 적용한다.

## W2 새 실데이터 재생에서 손상 재발

첫 W2 전체2,325행·backup/restore PASS 뒤, 별도 새 replay_b가 중간에 SQLITE_CORRUPT로 중단됐다. 파일14,688,256바이트, SHA256 f8a8684ff572d00a365c2721902f325cf4baf1edc86381f75dde21d7d8adcb2b, header2/2(WAL)다. SafeSQLite가 PRAGMA synchronous=FULL 연결 단계에서 오류를 받고 review marker·owner fatal latch로 중단했다. 당시 현재 여유 공간 약25GiB/inode96%로 현재 quota 고갈 증거는 없으나 과거 원인을 증명하지 않는다. 최초 W1 파일의 rollback header와 달라 동일 원인이라고 확정하지 않는다. 재생 실패본은 quarantine에 read-only 복사·해시 보존하며 repair/자동재시도하지 않는다. 58개 crash/15개 추가 시험의 PASS가 이 실제 실패를 무효화하지 않는다. 원인 해소·실제 저장소 반복 실행 전 영속성 게이트는 BLOCKED다.

## 대조 실험과 제한

같은 저장소에서 앱·ML import 없는 stdlib SQLite WAL/FULL 단독 실험은 3,000개 8,192바이트 payload transaction, 30번 integrity/count/header 검사 PASS(최종26,120,192바이트, 약5.375초). 별도 휘발성 tmpfs에서 같은 원본 모델·Runtime 전체2,325행은 성공하고 core/forecast 해시가 W1·첫W2와 정확히 일치했다. 휘발성 메모리 저장소는 영속성 해결책이 아니며, 이 대조가 특정 FS·앱·SQLite 원인을 확정하지도 않는다. 실패 원인과 durable-volume 해소는 미완이다.

strace 실행은 ptrace EPERM으로 차단돼 syscall 기록0이다. 우회·권한 확대를 시도하지 않았다. [실제 재발](w2_live_failure.json) · [단독 성장 시험](w2_stdlib_growth.json) · [tmpfs 대조](w2_tmpfs_control.json). 최종 G-INT3 BLOCKED_RECURRENT_SQLITE_CORRUPTION.
