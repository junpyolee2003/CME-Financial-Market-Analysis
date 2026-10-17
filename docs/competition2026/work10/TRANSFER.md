# MNQ Work10 통합 전략 이관 패키지

기능 목표는 **가격·뉴스·ML→LONG/SHORT/HOLD→1계약 연구 포지션→ProgramGarden 출력**이다. 전략 `work10.integrated.research.v1`은 새 별도 정책과 DB를 사용한다. Work8 동결 Forward 평가·원장은 변경하지 않는다. 모델/전략 승인0, 성능 승인false, 외부 주문 권한false다.

## 구조와 결정 규칙

`Strategy.step(completed_bar, news_snapshot=None, model_artifact=None, state=None)`가 공개 Python 인터페이스다. 동일 인터페이스를 loopback `/strategy/v1/step` JSON 포트로 제공한다. 호출은 원장 트랜잭션 하나로 가격 이력·FakeBroker·결정을 함께 commit한다.

- 기존 기술적 후보를 재사용한다. 반대 방향 후보가 하나라도 함께 나오면 HOLD. 같은 방향 후보에는 기존 W1의 TREND2/BREAKOUT3/PULLBACK2/MEAN_REVERSION1 완성 봉 확인 규칙을 적용한다. 확인된 후보들의 방향과 ATR 보호 기준이 모두 같을 때만 공통 신호로 결합한다. 다수결·가중치·최고 수익 전략 선택은 없다.
- 정상이고 사용 가능한 Gold 방향이 가격과 반대이거나 사건 conflict이면 HOLD. 뉴스 없음/오래됨/오류는 가격 단독 연구로 계속한다. 뉴스만으로 신규 진입하지 않는다. 기존 Gold 가용 시각·브리지 receipt를 사용하며 미래 뉴스는 제외한다.
- 설정한 JSON 모델을 실제 추론한다. 출력 방향이 가격과 다르거나 기존 OOD 조건이면 HOLD. 아티팩트 없음/추론 실패는 명시적인 가격 단독 연구 폴백이다. 모델만으로 신규 진입하지 않는다. calibrated_probability를 수익성 증거로 승격하지 않는다.
- 기본 운영 모델은 **없음**이다. 포함된 LightGBM/XGBoost는 기존 `core_ml_pg_fixture.json`의 실제 저장 JSON을 복사한 합성 SDK 호환성 아티팩트다. 최고 모델/실제 운영 성능을 인정한 것이 아니다. 샘플은 지정하여 실제 load/inference를 실행한다. 임의 재학습은 없다.

모델 API는 기존 strict `core_predict` 산술, transform의 피처 순서·train median·clip·scale·missing mask를 그대로 사용한다. `technical_completed`와 `cfa_completed`의 기존 정의로 특징을 재현한다. 15분 입력은 완성된 5분봉3개만 합성한다. 외부 feature는 값·관측/수신/가용 시각·source hash가 있어야 하며 미래 입력은 거절한다. 누락은 고정 학습 median과 mask로 처리하고 출력에 명시한다. 모델 교체는 새 artifact hash와 새 별도 전략 원장을 지정한다. 기존 원장을 조용히 바꾸지 않는다.

## 포지션과 리스크

`FLAT → ENTRY_PENDING → HOLDING → EXIT_PENDING → FLAT`. 실제 주문이 아닌 **정확한 기존 BPlusFakeBroker**가 상태·체결·손익·보호 OCO를 소유한다. 1계약 cap, 기존 .001 위험 비율과 스트레스 사이징이 1계약을 허용할 때만 진입한다. 허용하지 못하면 HOLD다.

stop=기존 후보 ATR1.5, target=ATR3, 손절 틱 올림/목표 틱 내림은 기존 broker와 같다. 기존 stop-first/gap 보호·$1/side·1tick/side 연구 체결 비용을 유지한다. 신호는 기존 broker의 15분 만료 및 다음 **사용 가능 이후** 시가 체결 규칙을 사용한다. 가격 이상 시 새로운 체결/진입을 계산하지 않으며, 다음 유효 가격에서 보호를 먼저 처리한다.

보유15분이 되면 EXIT_PENDING을 저장하고 그 결정 가용 시점 이후 첫 실행 가능한 봉 시가에서 연구용 time exit를 수행한다. 따라서 봉 기반 연구 체결에서 정확히15분에 체결된다고 주장하지 않는다. 기존 `_protect`가 먼저이며, 같은 봉 청산 후 재진입하지 않는다. 보유/진입대기/청산대기 중 신규 신호는 HOLD다. 뉴스 반대는 신규 진입을 막으며 기존 보호 주문을 해제하지 않는다.

기존 E0 -6% soft pause / -10% hard lockout, 세션 -1%, 연속 stop REDUCED/PAUSED, UNKNOWN·포지션 불일치·보호 실패·중복 신호 차단을 유지한다. 원장 손상은 복구하지 않고 중단한다. 청산 후에는 새 봉의 가격·선택 뉴스·선택 모델로 별도 Work10 연구 재분석을 기록한다. 이는 기존 생산 C+ 전 프레임 승인과 구분하며 실제/외부 주문 승인이 아니다.

## 패키지 실행

Python3.12, 새 독립 폴더에서 ZIP을 푼다. 기존 Windows 개발 폴더·Gold 파일·Forward DB를 덮어쓰지 않는다.

```powershell
$env:PYTHONPATH = '.'
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# 합성 6단계 전체 전략→실제 SDK HTTPRequestNode→CodeNode 시나리오
.\.venv\Scripts\python.exe -m scripts.validate_work10_strategy --out .\demo-result
```

이 명령은 샘플 모델을 로드하여 HOLD→SHORT→보유→시간 청산 흐름, 중복 응답, 실제 프로세스 객체 재시작 후 상태 복구를 확인하고 새 QA DB·receipt·outputs를 만든다. 같은 out을 덮어쓰지 않는다. 시장 개장·Forward 관측·Telegram 로그인·계좌 연결이 필요 없다. 합성 데이터는 실제 성능으로 평가하지 않는다.

## ProgramGarden 이관

엔진·모델·상태 저장은 **별도 로컬 Python sidecar**에 있다. CodeNode는 입력된 엔진 결과 계약을 검증·출력한다. SDK 기본 sandbox에 sqlite3/파일/Telegram 실행 지원이 있다고 가정하지 않는다. 워크플로는 실제 SDK2.6.5/core2.6.2/finance2.0.2의 StartNode→HTTPRequestNode→CodeNode 규격이다. 브로커 노드와 credentials 배열은 없다.

```powershell
# 기본은 모델 미설정 가격 연구. --model은 명시적으로 선택할 때만 지정한다.
.\.venv\Scripts\python.exe -m scripts.work10_strategy serve --ledger .\runtime\strategy.sqlite3 --initialize --capability-file .\runtime\local-capability.txt --port 8767
# 샘플 ML 사용 시 새 원장: --ledger .\runtime\sample-ml.sqlite3 --initialize --model .\models\lightgbm.json
```

별도 터미널에서 새 실제 completed_bar JSON 입력(`input.example.json` 스키마, 현재 가격·시각으로 교체)을 준비하고 private workflow를 생성한다:

```powershell
.\.venv\Scripts\python.exe -m scripts.work10_strategy workflow --input .\my-current-input.json --out .\private-workflow.json --capability-file .\runtime\local-capability.txt --port 8767
```

`private-workflow.json`을 데스크톱 앱에 Import하고 CodeNode 실행을 허용한다. HTTP 포트는 **동일 컴퓨터의**127.0.0.1:8767이며 실제 계좌가 아니다. 생성한 private workflow의 로컬 capability는 Git/공유 패키지에 넣지 않는다. 배포된 `workflow.json`에는 placeholder만 있다. 앱에서 실행한 결과의 LONG/SHORT/HOLD·state hash·risk blockers를 확인한다. 예제의 합성 과거/미래 timestamp를 현재 실가격인 것처럼 쓰면 HOLD한다.

SDK에서 이 전체 HTTP+CodeNode 시나리오는 실행했지만 실제 데스크톱 앱/클라우드 환경은 실증하지 않았다. 클라우드의 localhost는 사용자 PC가 아니다. 클라우드 이관에는 별도 Python worker·영속 로컬 저장·사설 연결·환경변수·CodeNode 허용 여부를 해당 운영환경에서 확인해야 한다. 지원되지 않는 외부 프로세스/Telegram 세션/SQLite가 클라우드에서 자동 실행된다고 주장하지 않는다. 이 패키지는 로컬 hybrid 구조로 즉시 실행 가능하며 외부 배포는 하지 않는다.

## 가격·Gold 연결 포트

- `completed_bar`: exact MNQ contract, UTC close_time, OHLCV, actual received_at, complete=true. Work9가 만든 봉 또는 정상 Forward 관측을 전달한다. 마감 후60초 이내만 신규 연구 step을 허용한다. bar 시각, 실제 생성 시각, 실제 가용 시각은 출력에서 분리된다.
- Gold는 정규화된 Work8 `news_snapshot` JSON을 HTTP 입력으로 전달하거나 `serve --news-inbox <브리지DB>`를 사용한다. 후자는 SQLite mode=ro로만 읽고 뉴스 오류를 격리한다. Gold 수집기를 실행·변경하지 않는다.
- 자동 로컬 연결은 `follow --forward-source <기존ForwardDB> --ledger <새전략DB> --initialize [--model ...] [--news-inbox ...]`를 사용한다. 기존 Forward를 읽기 전용으로 추적하여 현재시각60초 안의 새 관측만 step에 전달한다. 원본 원장·정책·코드에 쓰지 않는다. 이 모드와 serve가 같은 전략 DB를 동시에 소유하지 않는다.
- 초기 기술적 warmup은35개 연속 봉이다. 새 원장에만 `--context <기존봉배열JSON>`으로 warmup을 제공할 수 있으며, 이 값은 새 독립 검증 표본이나 연구 성능이 아니다. 갭은 warmup과 확인 상태를 초기화한다.

## 상태·버전·재시작

엔진은 전용 `s10_meta/s10_state/s10_requests`와 기존 FakeBroker 재무 테이블을 한 SQLite에 저장한다. 다른 종류의 기존 DB를 받으면 수정 전에 거절한다. 신규 생성은 --initialize일 때만 허용하고 파일이 있으면 덮어쓰지 않는다. 같은 봉/같은 입력은 저장 결과를 반환하며 수정 입력은 HOLD로 거절한다. 다른 방향으로 같은 봉을 재결정하지 않는다.

OS owner lock(POSIX flock / Windows msvcrt)으로 단일 writer를 유지한다. 재시작은 같은 ledger·model·contract에서 --initialize 없이 실행한다. 소유권을 얻은 새 로컬 프로세스가 broker fence를 새로 얻으며 계좌 상태·history·진입/청산 대기를 보존한다. 단계 전체가 원자적이므로 commit 전 중단은 rollback되고 commit 후 재호출은 캐시된다. 클라우드 다중 호스트 lease로 확장하지 않는다.

model-manifest.json과 아티팩트 내부 feature_version/transform/model_hash가 버전을 정의한다. MANIFEST.json은 패키지 모든 파일의 SHA256이다. 기본 샘플과 실제 운영 모델의 성과 승인은 분리한다. 승인 모델/전략0, 실제 성능 미승인, 독립 Forward·호스팅 실증은 이번 기능 완성도 분모에 포함하지 않는다.
