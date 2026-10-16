# Axis 2 Stage 1·2 — 실데이터 최종 통합 Work 보고서 (2026-10-16 KST)

**실제 MNQ 단일 월물의 탐색 학습을 완료했다. 전략 수익성·PIT·외부 주문 승인은 부여하지 않았다.** 부모 HEAD `636a543bc819b1203e696bb3a3e748fa5836d901`, Gold 읽기 전용 참조 `63db5c540d0aab64505fc61ce447ce2143c4380a`. 최신 Work 지시서·광범위 연구 정책·21세션 QA·Stage1 판정/실행기·정량 ML/설계/계약 순서로 확인했다. 기존 `REAL_PIT_REVIEWED` 4개 조건과 모델 registry·B+ 주문 잠금을 그대로 보존했다.

## 단계별 판정

| 판정 | 상태 | 증거/경계 |
|---|---|---|
| Stage1 엔지니어링 | **PASS** | 원본 read-only QA·격리·UTC 가설·gap/계약 segment·1/5/15분·101소스/해시·특징 생성 |
| 전체 자료 탐색 사용 | **PASS / 사용자 승인 범위** | 21세션을 상한으로 쓰지 않음. 광범위 자료를 먼저 처리하고 비교군을 별도 선정 |
| PIT 인증 완료 | **BLOCKED** | LS 시간/DST/특별 세션/무거래/롤·실제 과거 수신 미인증. 추정 가용시각과 실제 수신은 별도 |
| Stage2 ML 코드 | **PASS (탐색 연구)** | 기존 학습/튜닝/교정/WFO·holdout을 재사용한 격리 EXPLORATORY_RETROSPECTIVE 실행 경로 |
| 실데이터 ML 학습 | **PASS (24개 연구 모델)** | 실제 사용자 원본·Axis1 archive로 학습·6개 공통 WFO·966개 공통 홀드아웃 |
| 뉴스 bridge | **PASS (인터페이스/오프라인 검증)** | 기존 Gold NewsItem/분류/중복 그룹을 읽는 SQL export+JSONL, 기존 NewsFact 연결 |
| 실제 Telegram/DB 수신 | **BLOCKED_EXTERNAL_INPUT** | 인증된 NewsItem export/DB/MTProto 접속 없음. 세션·키 복사/로그인/알림 발신 안 함 |
| 전략 G0~G5/모델 채택 | **INSUFFICIENT_EVIDENCE / 0개** | 회고 시점 가정·짧은 표본·독립 이벤트·비용/마진·실제 보호체결·C+ 전체 검증 부족 |
| 실제 대회/실계좌 실행 | **NOT_AUTHORIZED / 0건** | 날짜가 지나도 자동 활성화 없음. 별도 안전 검증·사용자 승인 필요 |

## 실제 접근·원본 보존

Work에 실제 존재한 `/workspace/scratch/ea1dc2415dfe/upload/ls_mnq_history_staging(2).sqlite3` 및 Stage1 ZIP/가격/manifest와 현재 repo의 Axis1 CSV를 읽었다. 사용자 PC에 접근한 것으로 보고하지 않는다. 원본 SQLite SHA256 **`ce2abc14dc4abb96b4ed2563f7b4f9973707bdb309757f1da8ad13683287193f`**는 읽기 전후 동일. 기존 ZIP SHA `5ab062873111659042cb4c6ce44540b469457756591ab6a31036a78614827329`와 출처를 유지했다. 새 scoped ZIP을 있다고 가정하지 않았고, 동일한 21세션 조건을 원본에서 직접 재현했다. LS 재수집·틱 검증은 반복하지 않았다.

| 실제 처리 | 행 수 | 설명 |
|---|---:|---|
| 원본 분봉 | 54,000 | immutable·MNQZ26 한 월물 |
| 격리 시각 | 6 | 수정 충돌5개는 최초 수집 당시 미완성에도 해당. 별도 미완성1개와 합쳐 중복 없는6개 |
| 탐색 허용 1분 | 53,994 | 저유동성22,181개도 태그를 보존해 조사. 전 구간의 틱/시간 인증 아님 |
| 완성5분 / 15분 | 8,568 / 2,535 | 구성 분봉·구간·봉 종료 경계 일치, 공백을 인공 봉으로 채우지 않음 |
| 21세션 비교 1/5/15분 | 28,980 / 5,796 / 1,932 | 기존 독립 QA와 정확히 일치 |
| 실제 학습행 BROAD / CLEAN21 | 5,318 / 4,830 | 완료5분35개 warm-up·5/15/60분 타깃 전체 유효·연속 segment 조건 후 |
| 수치 특징 관측 | 67종 | 기본132개 계약+별도 탐색 macro 이름공간. 없는 특징을 0/중립/확률로 채우지 않음 |

모든 행은 실제 contract·segment·원본 hash·관측/발표/수신/가정 available·수정 버전·availability_basis·역할을 보존한다. 실제 수신은 historical backfill 시각이며 과거 거래 당시 수신으로 재명명하지 않는다. MNQZ26를 NQ_CONTINUOUS로 바꾸지 않았다. 전체 원본은 연구 접근 범위지만 불완전 집계/공백/라벨/특징 이력 부족으로 모든 원본 행이 학습행이 되는 것은 아니다.

## 연결한 Axis1 소스와 한계

금리2Y/10Y·실질금리·curve·VIX/VXN·DXY·GC/SI/CL/NG·유동성/신용 archive, ALFRED true-first-release date, 공식 BLS CPI 두 NSA 지수의 발표/수정 기록, CFTC 포지셔닝을 시점 태그로 연결했다. 원래 101개 적격성 판정은 별도 보존했다. [소스 매트릭스](realdata_source_matrix.json), [특징별 관측/누락](realdata_feature_coverage.json), [연구 특징 사전](realdata_feature_dictionary.json).

일별 최종 archive는 관측일+1일, WALCL은 +8일, CFTC rule-date는 +3일의 **탐색 가설**로만 이용한다. ALFRED의 true-first-release는 날짜 다음날부터 쓰고, CPI는 기존 공식 발표+60초 정책을 보존한다. 수정된 월간 FRED를 해당 관측월 초에 이용하거나 CPI index를 surprise/consensus로 표시하지 않는다. 가용시각 추정이 보수적이라는 이유만으로 PIT 인증이 되는 것은 아니다. 오래된 값은 TTL 경과 시 null이 된다. 시장 archive 상당수는 9/18에서 끝나므로 10월 구간의 실시간 최신 특징을 갖췄다는 주장을 하지 않는다.

NG 연구의 `current_news_market_reaction.csv` 6행도 확인했다. 이는 EIA 날짜·재고와 사후 Yahoo 가격 반응 표이며 원문 뉴스/정확한 수신/컨센서스가 없다. 미래 same/next-session response를 입력 특징에 넣지 않았다. Part6/7 동결 장기 예측과 기존 31입력 모델을 덮어쓰거나 분 단위 신호로 바꾸지 않았다.

## Gold 뉴스 시스템 재사용

Gold의 README·worker.py·Telegram envelope·normalize/analyzer/dedup/events/types·scoring·Prisma·Railway 배포 지침을 읽었다. 새 수신기를 복제하지 않고 `scripts/export_gold_news_readonly.sql`로 기존 NewsItem/NewsSource의 공개 뉴스 필드만 읽는다. `psql --no-psqlrc --quiet --tuples-only --no-align --file scripts/export_gold_news_readonly.sql > gold-news.jsonl`은 **이미 허가된 DB에서만** 사용한다. 이번 Work는 DB에 연결하지 않았다. `quant/news.py` NewsFact/news_cells를 재사용해 숫자 후보로 연결한다.

게시·실제 수신·분류·저장·push·복구·정정 시각을 분리한다. event.updatedAt을 최초 수신으로 쓰지 않는다. 원본 테이블에 live/history acquisition과 edit 이력이 없으면 UNKNOWN으로 둔다. 숫자·국가·부정/방향·45분 anchor 충돌을 보존하고 단순히 기사 수만큼 독립 사건/중요도를 늘리지 않는다. 중요도와 confidence는 별도 editorial feature이고, measured market magnitude나 교정 확률로 사용하지 않는다. 뉴스 헤드라인에 주문/손절 지시 권한이 없다.

실제 과거 NewsItem archive는 없음. Gold의 `public-news.initial.json`은 수동 링크6개이고 exact publication/receipt/body hash가 없어 학습에 넣지 않았다. 기존 news_probe도 event_count0/실패 기록이다. 따라서 **TECH_NEWS와 FULL은 UNAVAILABLE**이며 뉴스 없는 복제 모델을 학습 성공으로 표시하지 않았다. 실제 Telegram·Railway 배포·세션·키·외부 알림 성공은 주장하지 않는다. SQL export는 read-only transaction/명시적 열 목록이며 계좌·키·세션·alert recipient를 읽지 않는다.

## 실데이터 모델 비교

Ridge/Logistic, 5·15·60분. 기술 단독/기술+매크로 두 실제 관측 조합×두 모델×세 구간×두 품질 집합=24개. 동일한 시간의 6개 expanding WFO와 clean 기준966개 홀드아웃을 사용한다. 광범위 모델은 이전 광범위 자료를 학습하지만 최종 비교는 공통 결정시각에서 수행해 표본 차이를 숨기지 않는다.

튜닝·특징 선택·표준화·median+missing mask·1%/99% winsor bounds는 학습 구간에서만 적합했다. 실제 충격 타깃이나 원본을 outlier라고 지우지 않았다. 최대60분 purge와60분 embargo, 별도 calibration200행/내부 purge를 적용했다. 같은 UTC 표기 변경·노출된 미래 타깃과 겹치는 holdout 재사용은 차단한다. BROAD/CLEAN과 모든 후보는 한 사전 정의 family로 함께 seal했다.

**아래는 PIT 미인증 회고 실험이다.** $100,000·1 MNQ, close-to-close 비중첩 가정. 비용은 편도 $1+1tick의 **연구 가정**이며 실제 LS 수수료/마진 검증이 아니다. 순손익·MDD는 계좌 기준으로 환산했고 원래 가격 분수 수익 지표와 구별한다. 

| 품질 | 분 | 조합 | 모델 | Holdout 거래 | 순손익 $ | 계좌 MDD % | CVaR95 $ | Brier |
|---|---:|---|---|---:|---:|---:|---:|---:|
| BROAD | 5 | TECHNICAL | ridge | 355 | -1068.00 | 1.338 | 92.3056 | 0.2510 |
| BROAD | 5 | TECHNICAL | logistic | 218 | -1033.00 | 1.102 | 122.4545 | 0.2510 |
| BROAD | 5 | TECH_MACRO | ridge | 369 | -1621.50 | 1.728 | 100.2368 | 0.2522 |
| BROAD | 5 | TECH_MACRO | logistic | 158 | 58.00 | 0.431 | 105.0625 | 0.2533 |
| BROAD | 15 | TECHNICAL | ridge | 260 | -1024.00 | 1.204 | 161.5000 | 0.2484 |
| BROAD | 15 | TECHNICAL | logistic | 220 | -1459.50 | 1.546 | 187.6364 | 0.2497 |
| BROAD | 15 | TECH_MACRO | ridge | 270 | -1301.00 | 1.538 | 171.3929 | 0.2508 |
| BROAD | 15 | TECH_MACRO | logistic | 190 | -1429.50 | 1.433 | 172.6000 | 0.2587 |
| BROAD | 60 | TECHNICAL | ridge | 82 | -1366.50 | 1.757 | 312.3000 | 0.2960 |
| BROAD | 60 | TECHNICAL | logistic | 84 | -1588.00 | 1.982 | 330.8000 | 0.2785 |
| BROAD | 60 | TECH_MACRO | ridge | 82 | -1248.00 | 1.857 | 357.5000 | 0.2877 |
| BROAD | 60 | TECH_MACRO | logistic | 82 | -1559.00 | 1.888 | 316.0000 | 0.2738 |
| CLEAN21 | 5 | TECHNICAL | ridge | 449 | -1046.50 | 1.232 | 92.0652 | 0.2525 |
| CLEAN21 | 5 | TECHNICAL | logistic | 290 | -788.50 | 1.100 | 91.6667 | 0.2542 |
| CLEAN21 | 5 | TECH_MACRO | ridge | 409 | -2074.50 | 2.181 | 106.5000 | 0.2538 |
| CLEAN21 | 5 | TECH_MACRO | logistic | 255 | -592.00 | 0.671 | 94.7692 | 0.2591 |
| CLEAN21 | 15 | TECHNICAL | ridge | 286 | -1059.50 | 1.730 | 162.6333 | 0.2564 |
| CLEAN21 | 15 | TECHNICAL | logistic | 232 | -1135.50 | 1.235 | 171.4167 | 0.2721 |
| CLEAN21 | 15 | TECH_MACRO | ridge | 244 | -2052.50 | 2.355 | 197.8077 | 0.2506 |
| CLEAN21 | 15 | TECH_MACRO | logistic | 158 | -1664.50 | 1.863 | 225.0625 | 0.2512 |
| CLEAN21 | 60 | TECHNICAL | ridge | 83 | -2212.50 | 2.424 | 332.7000 | 0.2911 |
| CLEAN21 | 60 | TECHNICAL | logistic | 81 | -2308.50 | 2.354 | 309.6000 | 0.2849 |
| CLEAN21 | 60 | TECH_MACRO | ridge | 81 | -1718.50 | 2.045 | 314.8000 | 0.2984 |
| CLEAN21 | 60 | TECH_MACRO | logistic | 82 | -1352.50 | 1.755 | 353.7000 | 0.2855 |

24개 중23개는 이 비용 가정 아래 홀드아웃 손실이다. BROAD·5분·TECH_MACRO Logistic의 +$58도 단순 관측치이며 비용2배에서 음수이고 여러 후보를 본 뒤의 새 승인 근거가 아니다. 이 양수 조합을 사후 채택하지 않았다. WFO로만 후보를 고정했고 실제 채택0/INSUFFICIENT_EVIDENCE다. 기술+매크로가 일관되게 기술 단독을 개선했다는 증거도 없다. 확률 교정은 시간순 calibration 적합/Brier로 진단했으나 검증된 실운용 확률은 없다. CVaR/MDD·비용1/2/4배·세션/품질/기술 추세별 분해·표준화 계수 기여는 별도 전체 연구 보고서에 있다. 계수 크기는 인과 기여가 아니며 상관 특징을 독립 증거로 합산하지 않는다.

## B+ Shadow와 별도 OHLC 실험

실제 연구 bundle/특징/계좌 스냅샷을 기존 B+ select_candidate·size_contracts·AccountRisk·weekly governor에 연결했다. RESEARCH release의 후보는 실제 기대값과 무관하게 거절되어 **FLAT·0계약**. 엄격한 일반 infer도 EXPLORATORY bundle을 거절하고, 전용 회고 산술 재생만 허용한다. register_validated 승격 거절/registry0을 실제 실행했다.

별도 다음 시가 OHLC 후보 실험: 확정5분2개·다음봉시가+불리 슬리피지·stop-first·gap·고정 stop/final target·사전 time-exit·정수 동적 위험 크기·연속 손절 축소·E0 -6/-10을 재사용했다. 실제11거래 **-$9**, MDD약0.0955%, 종료위험 REDUCED. 이 결과는 실제 브로커/ProgramGarden 체결 성공이 아니다. 정식 NQ/뉴스·완전한 C+·원장 재시작·마진/수수료·호스팅 검증이 없으므로 G5/B+ 전체 동작 동등성을 주장하지 않는다. 실제 기존 B+의 C+·긴급 청산·진입 승인 경로는 변경하지 않았다.

## 실행·회귀

- Python trading251 + Stage1 26 = **277 PASS**. 추가20개 테스트는 뉴스 중복/복구/수신 지연/정정/충돌/미연결·비밀 필드 거부, 원본 불변·전체 범위·타깃 구간·train-only robust·격리 연구 학습·PIT 승격 거절·실제 다음시가 stop-first를 검증한다.
- 기존 백엔드244 PASS, 로컬 과거 Git 객체 비교1개 제외. CI 전체 이력에서 원래 검사를 다시 실행한다.
- Next60 PASS, 타입/production build PASS. 새 실제 연구 관제는 학습24와 승인0/PIT미완/뉴스불가를 구별한다.
- ProgramGarden 실제2.6.5 CodeNode 수치5사례 PASS: 탐색 bundle 차단을 추가. 기존9+B+12도 CI 회귀. broker/credentials 노드0.
- 원시→특징 전체를 두 번 생성해 hash 일치. 같은 고정 모델/계좌/특징의 Shadow도 두 번 일치. 이는 재현 검증이며 별도의 독립 OOS 두 번이 아니다.
- 로컬 Chromium 실행 파일 부재로5개 브라우저 테스트는 실행 실패. production 서버/API 기동과 별개로 CI Chromium 결과를 확인해 아래 기록한다.
- 실제 학습 후 OHLC WATCH 상태에서 side 키가 없는 오류를 수정했다. 고정 학습 모델/계획/입력 hash를 검증하는 `--resume-postprocessing`으로 후처리만 복구했으며 홀드아웃을 다시 튜닝하지 않았다. FRED의 `.` 결측도0으로 바꾸지 않고 누락 처리했다.

CI·최종 코드 SHA: 커밋 후 확인해 이 보고서/체크포인트에 추가한다.

## 재현과 인계

```bash
python -m pip install -r requirements-dev.txt -r requirements-mnq.txt -r requirements-stage1.txt
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python -m services.trading.bplus.quant.retrospective.runner \
  --db /absolute/path/ls_mnq_history_staging.sqlite3 \
  --stage1-release /absolute/path/stage1_abc/release \
  --root . --out data/runtime/competition2026/realdata-new \
  --allow-exploratory-retrospective
# 허가받은 실제 NewsItem export가 있을 때만: --news-jsonl /private/path/gold-news.jsonl
# 이미 seal된 동일 결과의 후처리 복구만: --resume-postprocessing
python -m services.trading.bplus.news_bridge.gold --input /private/path/gold-news.jsonl --asof 2026-10-16T08:26:45Z --output news-numeric.json
python -m pytest -q tests/trading tests/test_axis2_stage1.py
```

주요 코드: `quant/retrospective/{importer,sources,features,study,inference,shadow,runner,status}.py`, `news_bridge/gold.py`, 기존 learning/portable의 명시적 탐색 분기, FastAPI `/api/v1/trading/bplus/exploratory`, Next 관제. 입력 archive·학습행·모델 원본은 ignored runtime에만 저장하며 Git에는 코드·스키마/해시/요약/검증서만 반영한다. 원본/팀원 브랜치/동결 산출물과 비밀정보는 보존했다.

다음 필요한 외부 항목은 정식 LS 시간/세션/무거래/롤 명세, 진짜 NQ 연속·활성 MNQ 연결, 실제 과거 뉴스/기업 실적/컨센서스 수신·정정 archive, 독립 기간·이벤트·확인된 비용/마진, hosted ProgramGarden/대회 권한이다. 이들이 없다고 탐색 학습을 막지 않았고, 탐색 학습 성공으로 운영 승인도 부여하지 않았다. 새 파라미터/특징을 시험할 때 이미 seal된 홀드아웃을 재사용하지 않는다.

## 동시 인계 변경 보존

작업 중 `efa319d6198c62c84a17815fd36eb78d876a0529`에 추가된 **향후 최종 LS/PG 주문 전송 경계의 MNQ-only 정확한 활성 월물 allowlist** 요구를 읽고 보존했다. 실제 NQ/다른 자산/만기·불명·MNQ_CONTINUOUS·문자열 부분 일치만으로 주문 금지, 모든 진입/보호/청산/정정에 같은 검증, 뜻밖의 비MNQ 포지션은 자동 거래 없이 수동 대사가 미래 실행 승인 조건이다. 이번 탐색 코드의 MNQ 명명은 주문 전송 계층 인증이 아니며, 외부 전송기를 구현/활성화하지 않았다.

## 별도 데이터·모델 납품

`CME_Axis2_RealData_Research_2026-10-16.zip` — 18개 구성 파일, 15,784,828 bytes. 실제 처리1/5/15분·전체 연구행·모델JSON·WFO/OOS 전체보고서·원본/출력hash·101소스·격리·holdout ledger를 포함한다. 원본SQLite/비밀키/세션/계좌정보/코드repo를 중복 포함하지 않았다. ZIP SHA256 **`946e3694d90494b7ae607e31f955b93b14c242774e251089a14e441efa4e5b67`**. 압축 무결성 및 manifest의 모든 파일 hash를 검증했다.

## 최종 GitHub CI · 납품 확정

실행 코드 **`afe649ed7645e7c9472109155bdf81c57eeceaea`**, [CI38876932015](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/actions/runs/38876932015) **4개 job SUCCESS**. 로그에서 Python trading251·Stage126·전체 Git 이력 backend245, Next60·타입검사·production build, 실제 Chromium5, ProgramGarden 기존9+B+12+수치5를 확인했다. 로컬에 없던 frozen Git 객체 비교도 CI에서 성공했다. [CI 기계 영수증](realdata_ci_results_2026-10-16.json).

학습 데이터만 사용한 실제 `BROAD:15:TECHNICAL:ridge` 모델을 같은 seed/버전으로 두 번 재적합하여 원래 저장 모델과 **bitwise JSON/hash 동일**함을 추가 확인했다. 모델 hash `342f8d97d2bf1f3af3ecb78d9f9ce8760bc38fca062450f68ded491977eac544`. holdout 재선택/새 평가 없이 수행한 재현 검증이며 새 OOS 근거로 세지 않는다. [재적합 영수증](realdata_refit_replay.json).

코드·실데이터 수치·검증서를 `competition-mnq-2026`에 반영했다. 동시 추가된 미래 MNQ-only 최종 주문 gate 지시를 부모 `efa319d`로 보존했다. Gold HEAD `63db5c5`가 작업 후에도 동일함을 API로 확인했다. NASDAQ100·팀원 원본·원본 archive·동결 모델에 변경을 가하지 않았다. 최종 후속 문서 커밋은 이 성공한 코드 CI 결과만 기록한다.

최종 판정은 **엔지니어링 PASS / 탐색 연구 PERMITTED / 실제 탐색학습 PASS / 운영 PIT BLOCKED / 전략 승인 INSUFFICIENT_EVIDENCE(0) / 외부 실행 NOT_AUTHORIZED(0)**다.
