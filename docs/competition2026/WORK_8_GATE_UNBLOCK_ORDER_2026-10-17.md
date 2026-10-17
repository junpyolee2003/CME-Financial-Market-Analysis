# Work 2 — 8개 미충족 게이트 집중 해소 (2026-10-17)

## 우선 업무
원본 S0~S4 Work는 CI4/4 PASS, 17/25 수용·S0 40 / S1 60 / S2 100 / S3 60 / S4 80을 입증했다. 이번에는 **17개 통과를 재개발하지 않는다**. 남은 8개 조건만 S0→S1→S3→S4로 해결하고, S5는 후속 준비 상태로 유지한다. `docs/competition2026/s04/acceptance_results.json`의 각 `checks[].status`가 현재 근거다.

## 이번 채팅에서 완료한 밑작업
- `scripts/s04_unblock_preflight.py`로 Work/Windows/WSL2의 **명시 지정된 로컬 파일·LS 모의키·Gold export·목표 디렉터리** 존재 여부만 오프라인 점검한다.
- 키·본문·로컬 경로·토큰은 출력하거나 저장하지 않는다. 시장데이터 권한, 뉴스 first-receipt, 독립 영속볼륨은 파일이 존재해도 아직 PASS가 아니다.
- CLI 예시(Work가 직접 파일 경로를 발견할 수 있는 실행 환경에서만):
```bash
python scripts/s04_unblock_preflight.py --env-file "<existing-local-project-env>" --ls-archive "<existing-readonly-LS-staging.sqlite3>" --gold-export "<authorized-local-Gold-NewsItem.jsonl>" --trusted-volume "<proposed-WSL2-ext4-root>" --out "<new-output>/eight_gate_preflight.json"
```
지정된 자료가 없는 인수는 생략해도 된다. 파일이 없는 경로를 생성하지 않는다. README 복사/업로드만으로 자료 실재를 증명하지 못한다.

## 작업 실행 순서 및 실증 대상

1. **S0 (3개)**: Work 실행 환경에 기존 `LS_DEMO_APP_KEY/LS_DEMO_APP_SECRET` 가 실제 접근 가능한지 점검. **사용자의 기존 LS증권 모의 시장데이터 구성**과 연결을 우선하되, 실거래 일반 키로 대체 금지. 사용자 승인된 read-only 가격 TR(o3105)·과거분봉(o3103) 범위를 정확한 월물 NQZ26/MNQZ26로 검증. NQ 지원 여부/시각·roll/continuous map을 자료로 증명. Macro CPI 이외 이벤트 published/received/vintage 사실을 대조, 없는 first-receipt를 합성하지 않는다.
2. **S1 (2개)**: LS o3103 공식 KST/Chicago/봉시작·종료 라벨, 거래소 휴장/특별세션/DST/roll을 공식 문서 또는 동일 원본의 독립 교차검증으로 입증. 기존 31,809 실제 연구봉 QA 재사용, 계좌 조회·주문 금지.
3. **S3 (2개)**: 팀 Gold 최신 read-only `NewsItem` export를 **허가된 환경**에서 가져오고 기존 exporter/audit/numeric+LS MNQ 반응 기록 연결. Live/archive first-receipt 차이 명시. 실제 기사 없으면 0이며 합성 QA를 실물로 둔갑시키지 않음.
4. **S4 (1개)**: 최종 Windows/WSL2 **독립 영속 ext4 볼륨** 확보 후 W3/SQLite WAL 원장+감사체인 복구·2writer·fencing·stop-first·24h soak 실제 실행. `/tmp` overlay 테스트는 목표 host 수용으로 불인정. 위험/주문 승인 게이트는 별도 보류.

## 작업 종료 조건
- 본문만 수정하지 말고 실제 수집·재생·테스트를 수행한 후 check별 상태·artifact SHA·관련 코드를 갱신하라.
- 완료된 17개 테스트·ML 모델을 반복 재학습하여 크레딧 소모하지 마라. 수용률 분모는 원래 25개 유지하고 미충족8개가 실제로 PASS로 바뀔 때만 진척률 상향.
- 새 실행환경에 로컬 키/Gold 자료/영속 볼륨이 없다면 그 사실을 즉시 드러내고 **사용자 PC에 연결된 Work 데스크톱 경로 활용**. 채팅·GitHub에 키를 복사하지 않는다.
- 외부 서비스 인증이나 원본 계좌 조회·실주문·모의주문·클라우드 배포는 사용자의 별도 승인 필요.
- W1/W2/W3 frozen data·`gold`·보호 브랜치 불변, 작업 PR#4 Draft 유지. `execution_permitted=false`, `G_INT3=BLOCKED`, `approved_models=approved_strategies=0` 유지.
- 종료 보고에는 원본 `acceptance_results.json` vs 신규 증거, 실제 NQ/minutes/news/soak 여부, 8개 체크 각각 PASS/기술 BLOCK/외부 BLOCK를 기록. `S2=100%`는 연구 공학 게이트일 뿐 수익/승인 아님.
