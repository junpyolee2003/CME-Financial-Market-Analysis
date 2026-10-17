# Work8 로컬 연결·Forward·모의운용

모든 Python 명령은 MNQ 저장소 루트에서 `PYTHONPATH=.` 설정 후 해당 가상환경으로 실행한다. PowerShell은 `$env:PYTHONPATH='.'`로 설정한다. 세 도구는 계좌·외부 모의계좌·클라우드에 연결하지 않는다. 선택 뉴스 입력 실패는 가격 계산과 분리한다. 주문 안전 차단은 유지한다.

## 1. 기존 Gold 실행 후 읽기 전용 연결

Gold 기준: `gold` 브랜치 `63db5c540d0aab64505fc61ce447ce2143c4380a`. 팀원 브랜치를 수정하거나 MNQ 브랜치에 통째로 병합하지 않는다. 별도 기존 Gold 작업 디렉터리를 사용한다.

최초 한 번만 Gold `macro-terminal/.env`의 `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`를 본인 값으로 설정한다. API 값·로그인 코드·2FA·session을 Git이나 보고서에 넣지 않는다. 발신 Bot 관련 변수는 비워 둔다. 기존 README대로 의존성을 설치한 뒤:

```powershell
# Gold macro-terminal 디렉터리: 기존 수집기의 인증 명령
.\.venv\Scripts\python.exe -m ingestion login
.\.venv\Scripts\python.exe -m ingestion test-connection
# 기존 Redis 없는 로컬 실행기: DB·분석·중복 제거·Telethon 재사용
powershell -ExecutionPolicy Bypass -File .\Start-Local.ps1
```

기존 UI `http://localhost:3002`에서 실제 source/headline/receivedAt/score를 확인한다. 수집기 연결 성공과 새 뉴스 수신은 구별한다. 시작 backfill을 실시간 최초 수신으로 표시하지 않는다. Gold가 이미 실행 중이면 중복 실행하지 않는다.

MNQ 디렉터리의 별도 터미널:

```bash
python -m scripts.work8_gold_connect --inbox /private/path/mnq-news.sqlite3 --initialize --gold-origin http://127.0.0.1:3002 --bars /private/path/current-mnq-5m.json
# 이후 동일 inbox에 한 번씩 추가 수신: --initialize 제거
python -m scripts.work8_gold_connect --inbox /private/path/mnq-news.sqlite3 --gold-origin http://127.0.0.1:3002 --bars /private/path/current-mnq-5m.json
```

고정 loopback UI의 `/api/health/telegram`, `/api/events?minimum=0`만 GET한다. 내부 `/ingest`·Telegram·PGlite 파일에 접근하지 않는다. 프록시와 리디렉션을 사용하지 않는다. 읽기 제한은 응답 8MiB, 요청당 5초, 최신 150 events다. 반복 실행·스케줄러는 자동 생성하지 않는다.

Gold는 기존 normalize→analyzer→dedup→저장 결과를 반환한다. `NewsEvent.items`의 원문 body는 기존 변환기로 해시하고 보존하지 않는다. CME에는 headline, source/message ID, 분석 분류, 점수, 처리 시각, bodyHash만 저장한다. Gold의 CPI·고용·FOMC·NASDAQ/반도체·WTI·NATGAS·지정학 분석 분류/중요도를 유지한다. API 첫 페이지는 전체 뉴스 이력의 완전성을 보장하지 않는다.

인증된 운영 UI만 접근 가능하면 기존 `scripts/work4_gold_local_browser_export.js`를 해당 UI에서 사용하고:

```bash
python -m scripts.work8_gold_connect --inbox /private/path/mnq-news.sqlite3 --initialize --metadata-jsonl /private/path/gold-export.jsonl --bars /private/path/current-mnq-5m.json
```

시간 규칙: `publishedAt`은 발표 시각, `receivedAt/classifiedAt/storedAt`은 Gold 처리 시각, `bridge_received_at`은 읽기 완료 후 측정한 MNQ 수신 시각이다. 사용 가능 시점은 기존 Gold 가용 시각과 측정 브리지 수신 시각의 최댓값이다. 같은 revision의 내용 변경은 충돌로 격리하며 임의 revision을 만들어 정정 이력을 가장하지 않는다. 인증·전체 편집 이력의 완전성은 별도다.

**실수신 E2E 확인:** 새 실제 뉴스의 source URL/ID와 Gold 저장·분류 시각을 확인하고, 도구의 `capture.status=OK`, `received_rows>=1`, `news.events/numeric`, `research.STRATEGY_READINESS`를 함께 보관한다. 정상 최신 가격 35봉 이상이 필요하다. 뉴스 의존 계산에는 관련 방향 정보가 있어야 하며 모든 뉴스가 방향 신호를 만드는 것은 아니다. `connected=true`만으로 E2E를 승인하지 않는다. 출력의 `actual_news_e2e_verified=false`는 운영 원본 대조가 자동화되지 않았다는 뜻이다. 이 Work는 실제 뉴스 수신을 실증하지 않았다.

실패 시 `capture.status=SOURCE_ERROR`, 종료 코드 2를 반환하고 기존 데이터는 보존한다. `--bars`가 있으면 가격 연구 결과도 출력한다. 지속 inbox 손상은 해당 도구에서 명확히 실패한다. Forward에서는 `open_news_feed()`가 손상 뉴스만 `SOURCE_ERROR`로 격리한다. 가짜 성공이나 새 빈 inbox 자동 복구는 없다.

## 2. S5 가격 Forward

기존 `quant/core_ml/forward.py`는 **동결 ML 모델 예측** 원장이다. 새 `integration/price_forward.py`는 **Work7 가격 가설 규칙**의 Forward 평가 원장이다. 두 목적을 혼합하지 않으며 ML 모델 재학습·선택을 실행하지 않는다.

기존 `core_ml_a_plan.json`의 6개 WFO 평가 구간은 이미 연구에 사용됐다:

| 학습 마지막 label UTC | 개발 평가 시작 UTC | 개발 평가 끝 UTC |
|---|---|---|
| 09-23 21:00 | 09-24 02:35 | 09-25 15:35 |
| 09-25 15:40 | 09-25 16:45 | 09-29 10:35 |
| 09-29 10:40 | 09-29 11:45 | 10-01 05:35 |
| 10-01 05:40 | 10-01 06:45 | 10-02 20:00 |
| 10-02 21:00 | 10-05 01:45 | 10-06 14:45 |
| 10-06 14:50 | 10-06 15:55 | 10-08 09:45 |

모두 2026년이다. 내부 검증/보정은 시간 순서의 inner folds 2·calibration 200·embargo 60분 규칙이다. Stage1 데이터 분할은 별도로 train 21,655 / validation 5,505 / test 4,619, 세션 경계 10-06·10-12이며 독립 거래 성능 증거가 아니다. 공개 최종 966행과 그 target 구간 10-08 16:15~10-14 21:00, 전체 조사 archive frontier 10-15 05:05, Work7 LS 재생까지 모두 제외한다.

기존 저장 모델은 ridge/logistic/LightGBM/XGBoost × 5/15/60분의 12 expert 구성과 고정 ensemble, WFO 6개 fold의 72 outer fits다. `realdata_refit_replay.json`의 BROAD:15:TECHNICAL:ridge 모델 해시 `342f8d97d2bf1f3af3ecb78d9f9ce8760bc38fca062450f68ded491977eac544`는 학습 4,289행의 기존 재현 결과이며 새 OOS가 아니다. Work7의 '24 가설'은 38회 warmed 계산 중 생성된 후보 **발생 건수**다. 독립된 모델 24개 또는 검증된 전략 24개를 의미하지 않는다. BREAKOUT/TREND/PULLBACK/MEAN_REVERSION/EVENT 계열의 연구 가설과 실제 승인·성과는 구별한다.

현재 제공 데이터에서 미노출 독립 평가 구간은 확보하지 못했다. 다음을 새 데이터 도착 **전에** 실행한다. `<WORK8_SHA>`는 이 구현이 들어간 최신 커밋 SHA다. context 파일은 이미 노출된 실제 LS 72봉이며 warmup 전용이다. 더 최근 가격을 context로 쓰면 exposure frontier도 함께 갱신한다.

```bash
python -m scripts.work8_forward freeze --ledger /private/path/mnq-forward.sqlite3 --source-commit <WORK8_SHA> --input docs/competition2026/work8/exposed_context.json --exposure docs/competition2026/work8/exposure.json
# 매번 새로 수신한 완성 5분봉 JSON 객체 한 개를 전달
python -m scripts.work8_forward observe --ledger /private/path/mnq-forward.sqlite3 --input /private/path/new-mnq-5m-bar.json --news-inbox /private/path/mnq-news.sqlite3
python -m scripts.work8_forward report --ledger /private/path/mnq-forward.sqlite3
```

Bar 객체: `{"close_time":"UTC ISO8601","open":29000,"high":29001,"low":28999,"close":29000.25,"volume":123}`. 배열은 context/Gold 연구 입력에 사용한다. Forward observe는 한 객체다. LS 수집/계좌 인증을 수행하는 도구가 아니므로, 기존 승인된 가격 수집 경로가 새 봉을 파일로 전달해야 한다. 새 봉은 freeze 이후 열린 완성 5분봉이어야 하고, 로컬 도구가 마감 후 60초 이내 받아야 한다. 과거 봉 backfill·중복·정정·미래·역순은 거절한다. 갭은 warmup을 재시작한다. clock 주입은 단위 시험용 API이며 CLI는 실제 UTC 시계만 사용한다.

동결 항목: 실제 실행 파일 해시, context/exposure, exact contract, 후보 선택 규칙, ATR stop 1.5/target 3, 1계약, 15분 time exit, 비용·지표·최소 관측 기준. 파일 해시가 변하면 기존 freeze 사용을 거절한다. 새로운 버전의 비교는 별도 계획과 원장으로 해야 한다.

평가 순서: 가격 단독 → 같은 가격 신호의 뉴스 확인 결합 → SMA20 방향/무거래 기준 비교. 모두 동일 규칙과 비용 1/2/4배로 계산한다. 수신 전에 열린 봉 시가에서는 진입하지 않는다. STOP 우선, 종료되지 않은 포지션은 평가 종료 시 강제 청산하지 않고 평가손익을 별도 표기한다. 수익률, bar-close/실현 기준 MDD, PF, 평균 이익/손실 비율, 승률, 빈도, CVaR95, 사전 정의 UP/DOWN/RANGE 국면별 결과를 출력한다. intrabar MDD·현실 체결 품질·거래 적합성은 실증하지 않는다. 연구 simulator는 주문 안전 승인 장치와 별개다.

최소 1,000봉·100 closed trades·20 UTC 관측일은 평가 자료를 모으기 위한 최소량이며 통과/수익 기준이 아니다. 도달 후에도 상태는 `AWAITING_INDEPENDENT_REVIEW`, `independent_oos_accepted=false`, 성능 승인 false다. 현재 관측 0건이다. 로컬 receipt와 해시 체인은 공급자 진위·외부 독립 보관 증명과 구별한다.

## 3. S6 로컬 FakeBroker와 ProgramGarden

`PaperSession`은 기존 ManagedRuntime/BPlusEngine/BPlusFakeBroker를 재사용한다. 시점별 보호 주문·기존 주문 체결 → 연구 계산 → 명시적 fake 요청 → 전체 재무 테이블 seal 순서다. 기존 .001 risk fraction·E0·사이징·정수 수량·중복·UNKNOWN·포지션 대사·보호 실패·손실 차단을 유지한다. 상태 투영 `paper_view()`에는 주문 명령이나 계좌 접속 정보가 없다.

```bash
python -m scripts.work8_paper --plan /private/path/paper-plan.json --ledger /private/path/mnq-paper.sqlite3 --initialize
python -m scripts.validate_work8_paper_sdk --out /private/path/new-sdk-evidence
```

plan은 `{"role":"RETROSPECTIVE","steps":[{"history":[Bar객체들],"at":"UTC ISO8601","id":"고유요청","submit":false}]}`다. 실제 외부 모의계좌가 아니라 파일 기반 유한 로컬 replay다. fake 주문을 시험할 단계에서만 `submit:true`를 명시한다. SYNTHETIC_QA 데이터는 별도 role/DB를 사용한다. 같은 id/같은 입력은 저장 결과를 반환하며 다른 입력이면 거절한다. 보호 주문은 뉴스 없어도 실행된다.

새 실행 소유자는 활성 lease를 탈취하지 않는다. 기존 프로세스 종료 후 마지막 heartbeat로부터 600초가 지난 다음 동일 role/정책으로 `--initialize` 없이 재개한다. 완료 단계 재조회는 캐시 결과다. 중간 `STARTED` 상태·원장 손상·seal 불일치는 검토 필요 상태로 차단하며 자동 재주문/빈 DB 재생성을 하지 않는다. 파일 누락·원장 차단 시 가격 연구는 독립 `evaluate()` 경로로 계속할 수 있고 해당 paper writer는 멈춘다. 24시간 검증 조건은 없다.

| 환경 | 이번 증거 | 남은 차이 |
|---|---|---|
| Python 로컬 FakeBroker | 주문·체결·포지션·PnL·보호 청산·재시작·차단 시험 | 합성 체결, 외부 계좌 아님 |
| ProgramGarden SDK 2.6.5 / core 2.6.2 / finance 2.0.2 | 새 상태 투영 CodeNode 실제 실행 3건 | 데스크톱 executor·플러그인·보안 설정 별도 |
| 기존 데스크톱 JSON Import/Export | Work6/7 결과 승계, 재감사 안 함 | 새 workflow를 실제 실행해야 함 |

사용자 앱 조작 최소 절차:

1. `validate_work8_paper_sdk`가 만든 `workflow.json`을 기존 ProgramGarden 앱에 Import한다. StartNode+CodeNode만 있고 credentials는 빈 배열인지 확인한다.
2. CodeNode 실행 허용 설정을 확인하고 로컬 executor가 실제 시작되는지 확인한다. 브로커 노드·계좌 연결은 추가하지 않는다.
3. 실행 결과가 동봉 `receipt.json`의 protect case와 일치하는지 확인하고 앱 버전·executor 버전·출력·실행 시각만 보관한다. SDK 성공만으로 이 단계를 완료 처리하지 않는다.

이 workflow는 모의운용 결과를 읽는 관찰자다. 앱이 파일·loopback bridge를 지속 호출하는 기능은 이번 변경에 포함하지 않았다. 로컬 Python 세션이 주문·보호·원장의 유일한 소유자다. 외부 모의계좌 주문·실계좌·배포는 전혀 필요하지 않다.
