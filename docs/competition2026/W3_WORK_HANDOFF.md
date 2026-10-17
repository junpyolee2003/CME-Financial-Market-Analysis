# W3 인계 — 2026-10-17

[최종 보고](W3_SQLITE_ROOT_CAUSE_AND_FIX_CLOSEOUT.md), [저장소 비교](W3_DURABLE_STORAGE_COMPARISON.md), [새 재생 receipt](W3_PERSISTENT_REPLAY_RECEIPT.json), [장애 결과](W3_FAILURE_INJECTION_RESULTS.json), [CI](W3_TEST_CI.json)를 먼저 읽는다.

G-INT3는 BLOCKED다. 원본 W1/W2 손상 원인 각각 UNDETERMINED. W3 연결 유지 정책으로 같은 Work overlay에서 새 전체 재생3회/복원/24체크포인트/감사 체인을 통과했지만 원인 재현·해결이나 검증된 대체 영속 volume은 확보하지 못했다. 계측된 연결별 대조1회와 새 tmpfs1회도 성공했으나 영속 성공 수에 합산하지 않는다. 원래 두 ZIP 실패 DB 해시는 그대로이며 분석 사본만 사용했다.

코드823abc7f599c0c8a7ed547e978a79742607380f5, CI39008681268 all4SUCCESS. Trading529,Stage1 26,backend245,Next66/type/build,Chromium8,PG64. 신규W3 tests13. W2 58kill/15오류+20snapshot reopen 회귀, W3 8개의 실제 os._exit 중단/복구+200동시writer갱신을 검증했다. 종료가 모두 SIGKILL이라고 표현하지 않는다. 운영 모델/전략0, 외부 계좌/주문0, execution_permitted=false.

실행:
```sh
python -m services.trading.bplus.w3.inventory --workspace . --out inventory.json
python -m services.trading.bplus.w3.replay --study R1/study --archive R1/archive --out NEW_OUTPUT
python -m services.trading.bplus.w3.replay --study R1/study --archive R1/archive --out NEW_BASELINE --per-transaction
python -m services.trading.bplus.w3.replay --study R1/study --archive R1/archive --out NEW_VOLATILE --ledger-root /dev/shm
python -m services.trading.bplus.w3.audit_verify --audit NEW_OUTPUT/transactions.audit.jsonl --out verification.json
python -m services.trading.bplus.w3.faults --out NEW_QA
python -m services.trading.bplus.w2.faults --out NEW_W2_REGRESSION
python -m pytest -q tests/trading tests/test_axis2_stage1.py
```

Python3.12+와 SQLite의 NO_CKPT_ON_CLOSE config 지원이 필요하며 미지원이면 fail closed한다. replay는 새 독립 ledger만 생성하고 기존 W1/W2 DB를 자동 이관하지 않는다. snapshot restore는 명시적으로 검토한 새 오프라인 QA 경로에만 허용한다. 로그에는 SQL 파라미터·키를 넣지 않으며 압축 전 원본 JSONL 전체 해시 체인을 검증한다. 60일 virtual-clock lease는 과거 sparse replay 전용이며 실제 호스트 heartbeat 정책이 아니다.

다음 저장소 작업: 권한 있는 독립 durable volume/호스트와 I/O trace를 확보하고 같은 모델/계측으로 반복 재생·backup/restore·checkpoint 중단·E0/UNKNOWN/fence 상태를 검증한다. /tmp는 현재 workspace와 같은 FS이므로 대체 volume이 아니다. PostgreSQL은 서버·컨테이너가 없어 검증하지 않았으며 adapter를 완성했다고 주장하지 않는다. fsync·전원/재부팅 및24h soak가 남았다.

Axis2 수익성 연구와 ProgramGarden/클라우드 신규 개발은 이번 W3 범위가 아니다. 별도 다음 Work에서만 시작한다. LS 실제/DEMO 접근·주문·미승인 registry 승격·10월19일 자동 활성화를 금지한다. S0~S6=70/80/85/20/80/5/45,가중59.5% 유지. Stage1/PIT·독립OOS·모델 승인 잠금도 그대로다.

납품 패키지 `CME_W3_SQLite_Persistence_2026-10-17.zip`: 110,101,926바이트/60항목, SHA256 `21d00d483827d447872687f82046883c21020126ccc53f40a86259e161afc753`. 전체 감사 로그·새 snapshot·실패 분석 사본·재현 명세를 포함하며 manifest 전 항목을 검증했다. Git에는 작은 코드·문서·receipt만 저장했다. [패키지 식별](W3_PACKAGE.json).
