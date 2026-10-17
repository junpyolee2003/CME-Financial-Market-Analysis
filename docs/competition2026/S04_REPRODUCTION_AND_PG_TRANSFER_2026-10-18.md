# 10월18일 ProgramGarden 이관·재현 절차

범위는 오프라인 연구/가상 실행이다. 사용자 PC에 접속하거나 데스크톱 이관을 실제 완료하지 않았다. 실행/모델 승인/계좌 연결/유료 클라우드는 계속 잠겨 있다. Linux Work SDK 검증과 Windows 데스크톱 실검증을 구분한다.

## 준비

1. Draft PR #4의 최신 납품 커밋을 새 디렉터리에 체크아웃한다. 기존 원장/연구 checkout을 초기화하지 않는다. 실행 브랜치는 `axis-s0-s5-evidence-hardening-20261017`이다.
2. Python **3.12**, Node **22.12 이상**, WSL2 Linux 파일시스템을 준비한다. W3 원장은 Linux 경로의 별도 영속 볼륨에 둔다. `/mnt/c`/네트워크/동기화 폴더의 WAL·fsync 보장은 별도 QA 전 승인하지 않는다.
3. 데이터 패키지 SHA/manifest를 먼저 확인한다. R1 ZIP `950474ba…28e1`, Stage1 ZIP `5ab06287…7329`, raw SQLite `ce2abc14…193f`. 원본은 읽기 전용 보존하고 ZIP은 별도 입력 폴더에 푼다.
4. `python -m venv .venv` 후 활성화하고 `pip install -r requirements-mnq.txt -r requirements-stage1.txt -r requirements-programgarden.txt -r requirements-dev.txt`를 실행한다. `cd terminal && npm ci`도 수행한다. 계좌 키/Telegram 세션을 복사하지 않는다.

아래 `$INPUT`, `$OUTPUT`는 사용자가 정한 데이터 디렉터리이며 새 출력 경로만 사용한다. 입력 파일의 괄호는 따옴표로 감싼다. 코드에는 기존 데이터를 덮는 재실행/자동 승격 옵션이 없다.

## S0·S1

```bash
python scripts/run_s04_source_evidence.py \
  --raw "$INPUT/ls_mnq_history_staging(2).sqlite3" \
  --candidate "$INPUT/MNQZ26_1m_conditional_candidate(2).csv" \
  --price-only "$INPUT/MNQZ26_stage1_price_only_PIT_candidate(1).csv" \
  --manifest "$INPUT/MNQZ26_stage1_release_manifest(2).json" \
  --release "$INPUT/stage1/release" --study "$INPUT/r1/study" \
  --out "$OUTPUT/source-new"
python -m pytest -q tests/test_axis2_stage1.py tests/trading/bplus/test_s04_evidence.py
```

기대값 1/5/10/15/60분 `31809/6356/3175/2116/528`, 원본 불일치0, 미래 PIT0. 원본 해시 불일치/공식 시간 미확인은 조용히 보정하지 않는다. 현재 NQ 권한 확인은 인증키 부재로 차단됐다.

가격 전용 소스 확인이 별도 허가된 환경에서만 다음 CLI를 사용한다. 이 CLI는 계좌 TR이 없고 token+o3105만 가능하다. 스냅샷을 진짜 연속 분봉/독립 Forward 봉으로 변환하지 않는다. 전용 demo marketdata 키가 없으면 네트워크0 차단 영수증만 나온다.

```bash
python scripts/capture_ls_marketdata.py --symbol NQZ26 --out "$OUTPUT/nq-quote-new.json"
python scripts/capture_ls_marketdata.py --symbol MNQZ26 --out "$OUTPUT/mnq-quote-new.json"
```

## S2 연구 재현

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python scripts/run_s04_ml_evidence.py \
  --study "$INPUT/r1/study" --out "$OUTPUT/ml-new"
python scripts/replay_s04_technical_baseline.py --package "$INPUT/r1" \
  --out "$OUTPUT/technical-new.json"
python scripts/summarize_s04_robustness.py --study "$INPUT/r1/study" \
  --ml "$OUTPUT/ml-new/report.json" --technical "$OUTPUT/technical-new.json" \
  --out "$OUTPUT/robustness-new.json"
python scripts/validate_s04_real_programgarden.py \
  --inputs "$OUTPUT/ml-new/real_parity_inputs.json" --out "$OUTPUT/real-pg-new.json"
```

12개 fold0 refit의 모델 해시는 기존 모델과 같아야 한다. 24개 actual CodeNode parity를 확인한다. 기본/운영 `core_predict`에 과거 백필을 넣어 통과시키지 않는다. `research_predict`는 EXPLORATORY_RETROSPECTIVE/RESEARCH로만 사용하며 신규 독립 OOS를 의미하지 않는다.

ProgramGarden CodeNode에는 JSON 모델과 math/json/datetime 계산 코드만 넣는다. LightGBM/XGBoost native import·파일 접근·네트워크 권한을 sandbox에 추가하지 않는다. 브로커 노드/계좌 credential은 넣지 않는다. Windows 데스크톱에서는 코드 검증, dry_run 1cycle, 출력 해시 동등성을 **새 증거**로 확보해야 한다. SDK에서 성공한 사실만으로 데스크톱 수용을 PASS로 만들지 않는다.

## 뉴스·RiskGate·W3 유한 실행

```bash
python -m pytest -q tests/trading tests/test_axis2_stage1.py
python -m services.trading.bplus.w2.faults --out "$OUTPUT/w2-fault-new"
python -m services.trading.bplus.w3.faults --out "$OUTPUT/w3-fault-new"
python -m services.trading.bplus.w3.shadow --study "$INPUT/r1/study" \
  --archive "$INPUT/r1/archive" --out "$OUTPUT/finite-new" --seconds 180 --max-events 20
python -m services.trading.bplus.w3.shadow --inspect "$OUTPUT/finite-new"
```

최종 상태 STOPPED, 20시점, NO_TRADE/수량0/외부 주문0을 확인한다. 시간 제한은 이벤트 사이의 cooperative 제한이다. 기존 원장에는 초기화 옵션을 사용하지 않는다. 재시작은 원본 DB+감사 체인을 함께 보존하고 W3 preflight/소유권·fence/E0/UNKNOWN을 검사한다. BLOCKED 또는 불명 상태에서는 원장 삭제·수리·자동 재시도·위험 증가 없이 중지한다. 마지막 정상 snapshot과 현재 audit tail 차이를 검사하고 기존 W3 backup/restore 절차만 사용한다.

Gold의 허가된 JSON 원문 export가 있으면 기존 `export_gold_news_to_bridge.py`/`audit_gold_news_bridge.py`와 `numeric.extract_gold_item`을 연결한다. ID/body hash·분류/저장/정정 가용 시각을 확인한다. exporter의 UNKNOWN origin/revision history를 최초 실시간 수신이라고 바꾸지 않는다. 뉴스 없이 EVENT 승인/확률 보정 결과를 만들지 않는다.

## Forward 준비와 종료

```bash
python scripts/prepare_s04_forward.py --package "$INPUT/r1" \
  --raw "$INPUT/ls_mnq_history_staging(2).sqlite3" \
  --source-commit ACTUAL_CHECKED_OUT_COMMIT_SHA --out "$OUTPUT/forward-new"
```

이는 신규 관측 시작이 아니라 로컬 봉인이다. 현재 54,000개 노출 ID와 미승인 모델/평가 규약만 기록하며 관측·예측·라벨은0이다. 공식 LS 시각/시장데이터 권한·완성봉/최초 수신 검증 후에만 기존 ForwardLedger에 MEASURED_RECEIPT 특징을 보낸다. 백필 허용 연구 wrapper는 ForwardLedger에 사용하지 않는다. 예측은 정답 전에 기록하고 5/15/60분 라벨은 성숙 뒤에만 기록한다. 노출/튜닝 자료는 독립 평가에 재사용하지 않는다.

API·프런트는 `npm test`, `npm run typecheck`, `npm run build`, `npx playwright install --with-deps chromium`, `npx playwright test` 순서다. 브라우저에서 결측/승인 거부와 G-INT3 차단을 확인한다. 시장데이터 키·세션은 대시보드/로그/GitHub에 싣지 않는다.

클라우드 쿠폰/호스팅은 **CLOUD_HOSTING_PENDING_COUPON**이다. 배포 준비 파일은 실행하지 않는다. 이전 소스 커밋으로 되돌릴 때도 원장/감사 증거를 그대로 보존하고, 초기 E0·위험잠금·UNKNOWN을 없애서 재개하지 않는다. 10월19일 자동 활성화와 계좌 접근은 이번 이관 절차에 포함되지 않는다.
