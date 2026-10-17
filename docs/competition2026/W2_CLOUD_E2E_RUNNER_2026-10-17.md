# W2 실행·배포 준비 — 2026-10-17

**CLOUD_HOSTING_PENDING_COUPON**. 무료 쿠폰·호스팅 권한 미확보. 유료 리소스 생성/결제 0건, 실제 클라우드 배포 0건. Docker/Podman도 이 환경에 없어 container 실행은 미검증이다. [준비 구성](../../deploy/competition2026/w2/README.md)의 상대 경로는 저장소 root `deploy/competition2026/w2/README.md`를 사용한다.

## 격리 설치·회귀

저장소 root의 새 Python 환경에서 실행한다. 실제 모델·원본 ZIP는 Git과 별도 제공되며 해시를 먼저 확인한다. LS·계좌 API/키는 필요 없다.

```sh
python -m pip install -r requirements-mnq.txt -r requirements-dev.txt
python -m pytest -q tests/trading tests/test_axis2_stage1.py
python -m services.trading.bplus.w2.faults --out NEW_QA_OUTPUT
python -m services.trading.bplus.w2.diagnostics --failed FAILED_COPY --normal NORMAL_A NORMAL_B --out NEW_DIAGNOSTICS --repo .
python -m services.trading.bplus.w2.replay --study R1/study --archive R1/archive --out NEW_REPLAY
python -m services.trading.bplus.w2 preflight
```

재생은 2,325행/27,900개 기존 예측/11,625개 후보, 0order/0fill을 강제하며 W1 두 정상 결과의 core·forecast 해시를 검증한다. source_data_hash·동결 plan hash를 새 ledger에 고정한다. 과거 virtual-clock용 60일 lease는 연구 replay 전용이며 실시간 lease 설정이 아니다. 새 학습·진짜 Forward 관측은 생성하지 않는다.

ProgramGarden은 별도 환경 설치를 권장한다.

```sh
python -m pip install -r requirements-programgarden.txt
python scripts/validate_w2_programgarden.py
python scripts/validate_w2_programgarden.py --study R1/study --archive R1/archive --out NEW_PG_OUTPUT
python scripts/validate_w2_hybrid.py
cd terminal
npm ci
npm test
npm run typecheck
npm run build
npx playwright install --with-deps chromium
npx playwright test
```

## 로컬 감독·상태·복구

`python -m services.trading.bplus.w2 init/run/standby/status/kill/snapshot/preflight/serve`가 제공된다. init은 명시적 새 연구 DB에만 허용한다. 기존 W1 ledger를 자동 이관하거나 빈 파일로 대체하지 않는다. role/source/model-policy/E0/config/journal pins는 owner마다 같아야 한다. bootstrap lease 종료 후 active/standby를 시작한다. 모든 실행은 유한하며 날짜가 바뀌어도 주문을 활성화하지 않는다.

기존 `BPlusFakeBroker`와 SQL을 공유하는 동일 호스트 두 프로세스의 경쟁·SIGKILL·인계·stale fence·partial·UNKNOWN·-6/-10·C+·kill·느린 callback·중복 RPC **24/24 PASS**. 네트워크/다중 호스트 분산 HA는 아니다. `/api/v1/trading/bplus/w2` 및 `/trading` 패널은 보고된 로컬 증거와 쿠폰 차단을 읽기 전용으로 표시한다. 호스팅 권한을 조회하거나 계좌에 접근하지 않는다.

컨테이너 준비는 nonroot/read-only root·models/local durable bind mount/healthcheck/resource limits/graceful signal/no restart-after-fault로 구성했다. 정상 standby 인계는 가능하지만 손상 DB를 자동 복원하지 않는다. 실제 이미지 digest, host IAM/권한·quota·fsync·백업·시간·모니터·private transport와 24시간 이상 soak는 쿠폰/호스트 확보 후 검증한다. 수동 승인 없이 배포/유료 생성하지 않는다. Forward source adapter와 실제 데이터 연결은 별도 차단 상태다.

로컬 첫 backend 검사 244 PASS/1 FAIL은 Git frozen object f84de286가 현재 checkout에 없어 발생했다. 로컬 Chromium은 브라우저 바이너리 미설치 및 다운로드가 잘못된 ZIP 응답으로 실패했다. 테스트를 우회하지 않고 fetch-depth0·Chromium 설치를 사용하는 GitHub CI에서 다시 실행한다. 최종 결과는 [CI receipt](W2_TEST_CI_2026-10-17.json)에 기록한다.

## 현재 영속성 실행 차단

실제 두 번째 full replay가 1,066개 로그 뒤 SQLITE_CORRUPT로 중단됐다. 새 실행기 준비와 유한 QA PASS는 실제 durable 저장소 승인이 아니다. 실패 ledger/marker를 유지하고 자동 복원·재시도하지 않는다. 다음 작업은 원인 조사와 검증된 persistent volume이다. tmpfs 전체 대조는 휘발성이므로 대회 운영 저장소로 사용하지 않는다.

최종 원격 CI39006848848은 backend245와 Chromium8을 포함해 4개 job 모두 통과했다. 기존 GC catalog 로딩 경합을 수정했다. 이 CI 성공은 실제 재생에서 재발한 영속성 차단을 해제하지 않는다.
