# Work7 구현·검증 및 다음 실행 인계 — 2026-10-18 KST

이번 작업은 **실제 코드 구현**을 완료했다. 시작 HEAD `ecb9efb74b3e01d5d595ae879f0471ad72210f38`, 시작 CI39056266517 4/4 성공, Draft PR #4를 확인했다. Work6의9개 변경은 정적 감사/기록이므로 반복하지 않았다. GitHub가 연결된 소스 사본을 사용했으며 사용자 Windows 원본·WSL 호스트·gold 브랜치는 수정하지 않았다. 최종 delivery SHA/CI는 커밋 후 PR 본문 및 사용자 인계 상단에 기록한다.

## 실제 동작이 바뀐 부분

1. **LS 입력**: `integration/ls_research.py`가 Chicago END를 사용자 승인 연구 규약으로 사용한다. 공식 시계 문서가 없어도 정상 가격은 연구 입력으로 처리한다. 원본 행·라벨·수신시각은 보존하고 UTC/가용시각을 별도 추가한다. DST 모호/비존재 시각, 미래·역순·상충 봉, 틱/OHLC 이상만 해당 계약 경로에서 격리한다. 가용시각은 봉 종료와 실제 수신시각 중 늦은 값이다.
2. **Gold 재사용**: `gold@63db5c540d0aab64505fc61ce447ce2143c4380a`의 Telethon 수집/체크포인트·복구, PGlite/PostgreSQL NewsItem, 수신·저장·알림과 dedup/API 스키마를 확인했다. 새 수집기를 만들지 않고 기존 `convert_events`, `GoldArchive`, 숫자 추출 및 반응 분석을 `integration/gold_feed.py`로 연결했다. 실제 브리지 수신 시각을 추가하고 멱등·정정 as-of·제한 재시도·장애 격리를 제공한다. metadata-only 입력에서는 제목 범위의 actual/consensus만 추출하며 본문 분석으로 주장하지 않는다.
3. **MNQ 엔진 연결**: 기존 `BPlusEngine`에 `research_cycle`을 구현했다. 가격 단독/가격+뉴스/동결 모델 준비 상태를 따로 반환한다. 뉴스 없음·오류는 가격 계산을 멈추지 않는다. 반대 방향 뉴스는 결합 전략만 비확인 상태로 둔다. 가격 가설 간 방향 충돌은 모의 신규 진입을 보류한다. 동결 JSON 모델은 기존 `research_predict`로 추론하며 새 학습·교체·성과 승격을 하지 않는다.
4. **상태와 실행 분리**: DATA_HEALTH/MODEL_READINESS/STRATEGY_READINESS/EXECUTION_SAFETY/ENVIRONMENT_APPROVAL을 별도 출력한다. 연구 계산 가능 여부와 외부 주문 권한은 다른 값이다. RESEARCH/BACKTEST/OFFLINE_PAPER/DEMO/LIVE를 구분하되 이 릴리스의 외부 주문 권한은 모두 false다. 명시적인 OFFLINE_PAPER 요청만 기존 정확한 FakeBroker의 정수 수량·MNQ $2/point·E0 손실 제한·fencing·멱등성·감사 기록을 사용한다. 중복 요청은 저장 결과를 반환하고 payload 충돌은 거부한다. UNKNOWN/포지션 불일치/손실 제한/C+/원장 손상은 신규 모의 주문을 막으며 가격 연구는 계속할 수 있다.
5. **기존 보호 경로 보존**: `W1Runtime.process`의 보호 주문·하드 손절 우선 처리와 기존 BPlus 전체 맥락 `cycle`은 변경하지 않았다. 새 가격 연구의 진입점은 `research_cycle` 및 `scripts/run_work7_research.py`다. 연구 계산은 주문 루프의 대체 계좌 연결기가 아니며 기존 보호 이벤트 처리·청산 흐름을 생략하지 않는다.
6. **짧은 복구 시험**: `evidence/bounded_recovery.py`가 기존 W2/W3 장애 매트릭스와 실제 supervisor SIGKILL/재시작·소유권·fencing·멱등·스냅샷·감사 시험을 묶는다. 기본600초, 최대1800초 한도이며24시간 하한은 없다. timeout/중단 시 전체 자식 process group을 종료하고 실패 상태로 남긴다. 항상 새 QA 디렉터리만 사용한다. `work3_host_acceptance.py`는 선택적 과거 soak 도구로 남기고 기본값을120초로 낮췄다.
7. **ProgramGarden**: 순수 공유 함수 `scoped_permissions`를 실제 CodeNode에서5개 상황으로 실행해 Python과 비교했다. 새 workflow는 StartNode/CodeNode만 있고 credential/broker node0이다. SDK 동등성은 데스크톱 실행 서버·hosted·스케줄링 실증과 구분한다.

## 실제 검증 결과

| 항목 | 결과 | 범위 |
|---|---|---|
| 실제 LS NQ/MNQ |3,600/360행, 격리0, 원본 불변|기존 아카이브 읽기 전용, 신규 수집0|
| 실제 MNQ 가격 연구 |5분봉72개, 충분 이력 후 계산38회, 가설24개|뉴스0에서도 독립 계산; 수익성/OOS 주장 아님|
| trading 회귀 |821 PASS|기존769+신규52|
| Stage1 회귀 |29 PASS|PIT/정정/세션/DST 처리 보존|
| ProgramGarden SDK |5/5 PASS|뉴스 선택성·UNKNOWN·모의/실거래 모드 잠금|
| 집중 복구 |58 crash+15 storage+9 spawn+28 회귀 PASS|실측 14.922초,600초 한도|
| 감사 증거 |완료 체인·체크포인트 검증, 변조 사본 거부|소프트웨어·로컬 프로세스 시험|
| 실제 사용자 WSL2/장기/재부팅 |이번 Work 미실행|필수24시간 조건은 폐지, 수행 사실을 만들어내지 않음|

원본 ZIP SHA256 `539fdd59feee00bb34e98db4f1add60b659cc0aba427c7a2a44243a286291543` 불변. 실제 가격 재생의 모든 prefix는 원래 봉 종료와 아카이브 수신 이후에만 노출했다. 과거 첫 수신으로 소급하지 않는다. 뉴스 실측 반응은 운영 뉴스가 전달되면 동일 어댑터로 수행할 수 있으며 이번 Work의 합성 뉴스 QA와 구분한다. 기노출 WFO를 독립 OOS로 재사용하지 않았다. 동결 모델/실데이터 재학습0, 기존55,800개 추론 재실행0.

## 수용 기준 개정 — 실행 증거와 정책 수용 구분

기존 `s04/acceptance_results.json` 및 `progress.json`은 **18/25 역사 기록 그대로** 보존했다. 현재 기준은 `s04/active_acceptance.json`이 가리키는 `work7/policy_acceptance_results.json`이다. 분모는25로 같지만 아래 **5개 판정 기준이 변경**됐으므로 동일 시험 점수 상승으로 해석하지 않는다.

| 이전 ID | 개정 ID | 개정 판정 |
|---|---|---|
| `NQ_CONTRACT_ROLL_SESSION_VERIFIED` | `LS_SINGLE_CONTRACT_RESEARCH_INGESTION` | PASS_TESTED |
| `LS_BAR_TIMEZONE_ENDLABEL_ATTESTED` | `LS_CHICAGO_END_RESEARCH_CONVENTION` | ACCEPTED_BY_POLICY |
| `DST_SPECIAL_SESSION_ROLLOVER_VALIDATED` | `LS_DST_QUARANTINE_AND_COMPLETED_BARS` | PASS_TESTED |
| `GOLD_AUTHORIZED_READONLY_EXPORT_OR_EXPLICIT_BLOCK` | `GOLD_TO_MNQ_OPTIONAL_ADAPTER` | PASS_TESTED |
| `RECOVERY_FENCING_DURABILITY_FAULTS` | `BOUNDED_FAULT_RECOVERY_ACCEPTANCE` | PASS_TESTED |

**개정 원장:22 PASS_TESTED +1 ACCEPTED_BY_POLICY +2 BLOCKED_EXTERNAL =25. 수용23/25=92%.** 네 항목은 실제 새 코드/시험으로, LS 시계 규약 한 항목은 사용자 정책으로 수용했다. 공식 공급자 문서 인증을 받은 것처럼 기록하지 않았다. 남은 두 항목은 매크로 최초 수신/빈티지와 실제 뉴스 반응 실측이며 가격 단독 연구의 전역 차단 조건이 아니다. 뉴스 수집·변환 기능 구현과 뉴스 전략 수익성을 별도로 표시한다.

| 지표 | 이전 기준 | 개정 기준 |
|---|---:|---:|
| S0 |60%|80%|
| S1 |60%|100%|
| S2 |100%|100%|
| S3 |60%|80%|
| S4 |80%|100% 소프트웨어 집중 복구|
| S5 |20%|20%|
| S6 |45%|45% 상속|
| Axis1 |60%|80%|
| Axis2 |69.33%|85.33%|
| Axis3 |45%|45%|
| 혼합 공학 진척 |65.5%|80.5%|

Windows/WSL2 장치별 복구·실제 Gold 서비스 수신·데스크톱 executor는 `IMPLEMENTED_UNVERIFIED` 구성요소로 따로 기록했다. 전체 공학 진척률은 거래 안전성·수익성·운영 승인율이 아니다. **G_INT3 BLOCKED, 승인 모델0/전략0, execution_permitted=false, 외부 계좌 요청0/주문0/유료 배포0.** BOUNDED_FAULT_RECOVERY_ACCEPTANCE는 소프트웨어 수용 기준이며 G_INT3 실행 승인 전체를 대신하지 않는다.

## 재현 명령과 다음 Work

검토한 완전한 체크아웃/가상환경에서, 매번 존재하지 않는 새 출력 경로를 사용한다. 원본 Windows 작업트리 reset/clean 또는 과거 원장 덮어쓰기는 하지 않는다.

```bash
python -m pytest -q tests/trading tests/test_axis2_stage1.py
python scripts/run_work7_research.py --bundle PRIVATE_VERIFIED_WORK3.zip --out NEW_LS_RESEARCH
python scripts/validate_work7_programgarden.py --out NEW_SCOPED_SDK
python -m services.trading.bplus.evidence.bounded_recovery --out NEW_RECOVERY --code-commit REVIEWED_40_CHAR_SHA --budget-seconds 600
python -m services.trading.bplus.evidence.bounded_recovery --verify NEW_RECOVERY
python scripts/build_work7_acceptance.py --legacy docs/competition2026/s04/acceptance_results.json --ls NEW_LS_RESEARCH/receipt.json --junit NEW_TEST_RESULTS.xml --bounded-dir NEW_RECOVERY --out NEW_POLICY_LEDGER.json
```

수용 원장 재생성 시 첫 테스트 명령에 `--junitxml=NEW_TEST_RESULTS.xml`을 추가한다. WSL2 장치 범위까지 확인하고 싶을 때만 bounded 명령에 `--require-wsl`을 추가한다. WSL2/ext4가 아니면 장치 시험 차단으로 명시하며 Work 소프트웨어 PASS와 혼동하지 않는다.24시간 켜둘 필요는 없다. 이미 실행 중인 이전 soak는 이 Work에서 조작하지 않았다.

Gold 운영자가 허가한 metadata JSONL을 전달하면 `--gold-export PRIVATE_GOLD_METADATA.jsonl`로 새 연구 실행기에 넣을 수 있다. 현재 파일 어댑터의 브리지 최초 수신은 실제 전달 시점이므로 과거 데이터로 소급 결합하지 않는다. 실제 신규 수신부터 prospective 연구를 하거나, 명시적인 연구 시점 규약의 과거 분석으로 분리한다. raw Telegram export/세션/키/기사 본문은 전달할 필요가 없다. 새 모델 학습보다 기존 동결 모델용 특성 snapshot·해시를 맞춘 연구 추론과 실제 뉴스 전달 확인이 다음 단계다.

장기 메모리/연결 고갈, OS 전원 손실·실제 재부팅, 실계좌·외부 주문, hosted executor, 전략 수익성은 이번 단기 시험으로 입증하지 않았다. 이 잔여 위험을24시간 필수 게이트로 다시 만들지 않는다. 소스/모델 핀·E0·원장·UNKNOWN 보호는 유지한다.

## 증거·실패 이력·변경 파일

`work7/summary.json`에 Phase별 상태, 초기 실패와 수정, 실측 시간, 미실증 구성요소를 보존했다. 최초 runtime datetime 직렬화 오류와 bounded CLI 모듈명 오류, 잘못된 단위 테스트 fixture/위험 예산 부족, 부분 소스 복원에 따른 기존 테스트 누락을 수정한 뒤 최종 검증했다. 실패를 PASS로 바꾸거나 출력 덮어쓰기는 하지 않았다.

`work7/code_manifest.json`은 변경 코드 SHA256, `policy_change_history.json`은 사용자 지시 해시와5개 매핑, `blocker_path_inventory.json`은 NO_TRADE 위치와 새/기존 경로 구분이다. `actual_ls_research.json`, `programgarden_sdk.json`, `bounded/`와 테스트 로그가 실행 결과다. CI에는 같은 집중 복구와 새 SDK 검증 및 JSON/로그 artifact 보관을 추가했고 기존4개 job은 유지했다.

토큰 잔량 백분율은 에이전트에 노출되지 않는다. 현재는 새 대규모 작업을 시작하지 않고 검증된 코드·영수증·최종 SHA/CI 및 다음 인계를 저장하는 단계다. 다음 Work는 최신 HEAD/CI부터 확인하고 이미 완료된 감사/정적 동등성/모델 재학습을 반복하지 않는다.
