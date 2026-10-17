# Work 2 — 실제 증거 연결 및 잔여 8게이트 판정

## 결과

브랜치 `axis-s0-s5-evidence-hardening-20261017`, 기준 HEAD `73560b09148c9ad7bb0c39641d8dabe1b36684fc`. 코드 `4d7d1d28d854a38a3b199a743c6bd2e55d64640b` 및 보완 `d7e5453f1a0844a034eaa7f56f8c7aa48477996a`. 최종 소스 `04e46afbce0b8002abdbe8162bf793a8cd91bffe`(운영 로직 `57b01cdc945e8184675a4ac33cac979fc09d927c`, 이후 QA만 보완). Draft PR #4만 갱신하며 #3·Gold·NASDAQ100·원본 연구는 보존했다.

**기존 PASS 17개 유지, 정식 추가 PASS 0개: 17/25(68%).** 실제 개발·수집·검증은 진행했지만, 요구된 독립 원본/공식 시각/Gold 내보내기/Windows 영속 대상이 없어 잔여 8개를 완료로 올리지 않았다. 로컬 LS NQ 접근 성공은 실제 관측으로 수용했다. 정식 게이트의 증거 대조 미완료를 NQ 공급자 접근 실패로 해석하면 안 된다.

| 단계 | 이전 → 최종 | 판정 |
|---|---:|---|
| S0 매크로·NQ | 2/5 → 2/5 (40%) | CONDITIONAL |
| S1 데이터·PIT | 3/5 → 3/5 (60%) | CONDITIONAL |
| S2 정량 ML 연구 공학 | 5/5 → 5/5 (100%) | PASS 유지; 수익성·모델 승인 아님 |
| S3 실제 뉴스 | 3/5 → 3/5 (60%) | CONDITIONAL |
| S4 전략·RiskGate | 4/5 → 4/5 (80%) | CONDITIONAL |

25개 동일 분모와 [전후 수용표](work2/acceptance_after.json), [진척도](work2/progress.json)를 보존했다. S0–S4 가중 수용률70%, S5=20/S6=45를 이월한 전체 잠정62.5%도 동일하다. 후자는 서로 다른 근거를 섞은 공학 추정이며 최종 거래 준비율이 아니다. Axis1=40, Axis2(S1~S5 가중)=69.33, Axis3 이월45 역시 같은 한계를 표시한다. 구현 하위작업의 신규 증거는 통과했어도 외부 실증이 남은 게이트 전체를 PASS로 바꾸지 않는다.

## S0 → S1: 실제 구현·실행

- 기존 `StagingArchive`의 MNQ 기본 허용목록을 유지하고, **분석 전용** `AnalysisArchive`에서만 NQ/MNQ 월물을 허용했다. 계약별 새 DB·단일 작성자 잠금·명시적 연결 종료·FULL 동기화·원본 최초 수신 보존·수정 격리·페이지 증거와 체크포인트의 동일 트랜잭션을 구현했다. 기존 SQLite를 자동 이관·수정·복구하지 않는다. 새 분석 수집 DB의 DELETE 저널과 기존 W3 운영 WAL은 용도가 다르며 W3 정책을 바꾸지 않았다.
- o3103 최대100페이지/페이지180봉, 1.1초 이상 간격, 역방향 진행/중복 커서 검증, 중단 후 이어받기, 응답 해시·요청/수신 UTC·provider timediff 원문을 저장한다. 호출 가능한 주소는 기존 OAuth+시장 차트뿐이다. 원본30개 probe JSON을 재조회 없이 가져오는 importer도 구현했다. 기존 probe는 이어받기 커서를 내보내지 않았으므로 커서를 만들지 않는다.
- `work2_capture_local.ps1`은 기존 PC `.env`를 그대로 쓰는 단일 실행기다. 기본 NQ20페이지와 **MNQ 최근2페이지만** 수집해 겹치는 구간을 비교한다. 기존54,000개를 재수집하지 않는다. Windows/Powershell 실행은 이 환경에 없어 미검증이며, Python 로직은 별도 단위·회귀 시험했다.
- 사용자의 실제 NQZ26 30봉/HTTP200/o3105 성공을 [관측 영수증](work2/local_access_receipt.json)에 반영했다. 원본 응답 SHA는 Work로 전달되지 않아 `null`, Work 신규 NQ 원시행0/LS 요청0으로 구분했다. 사용자 PC 폴더/앱키는 Work에서 접근되지 않았다. 키·세션을 이동하지 않았다. NQZ26을 연속선물로 표시하지 않는다.
- 보관된 LS TR 가이드 SHA `06ffdf77039de90fe904042d66292c1f5134572ade09c360193f0a0a3b65f751`: o3103 1TPS, time="현지시간", timediff="시차"를 확인했다. 기준 시간대·시차 부호·봉 시작/종료 정의는 없다. `-14`를 UTC 오프셋으로 인증하지 않는다. [가이드 판정](work2/clock_spec_receipt.json). 공식 포털 상세는 현 환경에서 충분한 정의를 제공하지 않았다.
- 기존 MNQ **31,809행**을 읽기 전용으로 새 시각 비교기에 입력했다. Chicago END 가설 불일치0, CPI 이용 가능 시각63,618셀 미래 결합0. **31,809행 모두 백필 수신이 과거 판단시각보다 늦음**을 기록했다. 실제 최초 수신 PIT 인증0. [실행 영수증](work2/clock_receipt.json). 원본 SQLite/CSV/ZIP 해시는 [원본 무결성](work2/input_integrity.json)과 일치한다.
- NQ 관측 라벨은10/16, 보존된 MNQ는10/15 종료여서 기존 자료끼리 동일 시각 가격 차이를 계산할 수 없다. 서로1초 다른 두 quote의1.5포인트 차이를 같은 시각 basis로 인증하지 않았다. 새로운 양쪽 수집/비교 CLI는 준비했으나 PC에서 실행하지 않았다고 명시한다.
- DST 중복/없는 시각, 미완성 봉, 수정 격리, 다른 월물, 중복·공백, START/END 가설 차이, 응답 오류·커서 정체·페이지 증거 쓰기 실패 시 전체 롤백을 검증했다. 합성 오류 시험은 실제 공급자 시계 인증과 구별한다. CME BrokerTec US repo 휴장을 MNQ Globex 휴장으로 잘못 사용하지 않는다.

## 실제 매크로 수신

BLS CPI·고용, Fed FOMC 일정·H15 금리 **4문서 HTTP200**. 원문은 별도 데이터 패키지, SHA·UTC 수신은 [매크로 영수증](work2/macro_receipts.json)에 있다. 최초 실행의 SOCKS 의존성 누락은 수정했고, 실패 로그도 보존했다.

| 자료 | 문서에 명시된 공개 시각(UTC) | 실제 Work 수신(UTC) | 빈티지 |
|---|---|---|---|
| CPI | 2026-10-14 12:30 | 10/17 13:18:05.031653 | USDL-26-1574 |
| NFP | 2026-10-02 12:30 | 10/17 13:18:05.154144 | USDL-26-1549 |
| FOMC 일정 | 단일 지표 발표시각 없음 | 10/17 13:18:11.262375 | 없음 |
| H15 페이지 | 미확정 | 10/17 13:18:11.366077 | 미확정 |

CPI/NFP의 실제 embargo 문구 두 형식을 파싱하고 본문 SHA를 대조했다. 과거 발표시각과 지금 받은 시각을 분리하며 과거 최초 수신·전체 개정 이력·당시 컨센서스가 있다고 가정하지 않는다. 숫자 모델 특징은 생성하지 않고 기존2개 CPI 연구 특징의 한계도 유지했다. 이 자료로 과거 PIT/독립 OOS를 PASS하지 않는다.

## S3: Gold 뉴스

Gold 최신 HEAD `63db5c540d0aab64505fc61ce447ce2143c4380a`를 읽기 전용으로 재확인했다. `macro-terminal`의 스키마·분류·중복 코드는 존재하나 실제 내보내기/DB 파일은 해당 Git 트리에 없다. Library의 정확한 파일명 검색 및 알려진 로컬 경로에서도 실제 허가된 export를 찾지 못했다. 이는 Gold DB가 비었다는 증명이 아니다.

기존 `GoldArchive`, `convert_events`, 숫자 추출 및 `reaction_labels`를 재사용해 실제 JSONL을 바로 입력할 수 있는 [뉴스 반응 CLI](../../scripts/work2_news_reactions.py)를 추가했다. 완료된 연속 MNQ1·5·15·30·60분 경로, 분류·저장·복구·정정 이후 가용시각, 중복 사건과 독립 사건 수, 가격 백필 실제 수신시각을 보존한다. 결과는 특징이 아닌 **사후 정답 표**, 원문 본문은 출력하지 않는다. 수정된 사건 버전들은 독립 투자 기회로 합산하지 않는다. 중요도는 확률이 아니며 NO_TRADE/미승인 상태를 유지한다.

**실제 뉴스0 / 실제 뉴스 가격 반응0.** 합성 테스트의 성공을 실제 뉴스 실증으로 표기하지 않았다. [뉴스 결과](work2/news_receipt.json), [접근 조사](work2/gold_access_receipt.json).

## S4: 저장소 및 위험

W2 **58개 강제 종료 +15개 추가 오류**, W3 **9개**(체크포인트/commit 전후8, 두 프로세스200회 쓰기1) 재실행 모두 PASS. 기존 fencing·UNKNOWN·E0·stop/TP 보호는 수정하지 않았다. 새 측정 soak는 W3 원장을 재사용해 180.015695초/12트랜잭션/12체크포인트, 무결성·페이지 수·스냅샷/새 경로 QA 복원·E0/UNKNOWN/실행잠금·감사 해시체인을 검증했다.

**Work overlay 대조만 PASS. Windows/WSL2 ext4 대상 실행0,24시간 PASS=false.** 작업 폴더와 `/tmp`는 같은 overlay이고 tmpfs는 영속 저장소가 아니다. [대상 preflight](work2/target_preflight.json), [실측 soak](work2/soak_control_receipt.json), [W3 장애](work2/w3_fault_receipt.json). 실제 WSL2 ext4 대상이 없으면 DB 생성 전에 차단한다. 대상 환경에서24시간 요청으로 시작할 CLI와 STOP 파일을 제공했지만 실행 시간은 요청값으로 대신하지 않는다. 프로세스 시험을 호스트 재부팅 내구성이나 과거 W1/W2 손상 원인 규명으로 인증하지 않는다. G_INT3는 BLOCKED다.

## 잔여 8개 — 코드 결함과 외부 증거 부족 구분

| 정식 조건 | 현재 증거 및 남은 차단 | 필요한 실제 입력 |
|---|---|---|
| NQ 접근 적격성 | 사용자 로컬 성공 수용; 정식 원본 해시/내용 독립 대조 미완료 | 기존 비민감 o3103 JSON |
| NQ 월물·롤·세션 | Z26만 관측; 같은 시각 양쪽 원본/롤 체인 없음 | 새 NQ/MNQ export, 구성월물·롤 규칙·상품별 달력 |
| 매크로 발표·수신·개정 |4실제 문서·2공개시각 분리; 과거 최초 수신/개정 chain 없음 | 당시 수신/개정 로그, 지표별 빈티지 |
| LS 시각 공식 인증 | 가이드의 현지시간/시차만 확인 | 기준시간대·START/END·timediff 기준 공식 답변 |
| DST·특별세션·롤 |31,809가설 일치, 음성 테스트; 상품·날짜별 공식 적용 미확인 | 공식 상품 세션 및 해당 월물 롤 근거 |
| Gold 실제 연결 | 읽기 전용 importer 및 분류 QA 준비 | 허가된 실제 NewsItem export |
| 실제 뉴스 반응 | 가용시각/정정/백필 보호 구현, 실제 행0 | 위 export와 겹치는 MNQ 원본 |
| 최종 호스트 내구성 | Work 대조·장애 QA PASS | Windows/WSL2 ext4 대상, 실제 장기 측정 및 복구 증거 |

모두 `BLOCKED_EXTERNAL`로 남겼다. 다른 게이트의 PASS를 취소하거나 분모를 줄이지 않았으며, 공식 문서/호스트 부재를 코드 구현 미완료와 혼동하지 않는다.

## CI 실패 원인과 수정

HA 시험 보완 **04e46afbce0b8002abdbe8162bf793a8cd91bffe**: CI39037069946의 W2 프로세스 시험에서0.8초 시험용 lease가 부하 중 정상 만료되어 STALE_EXECUTION_FENCE/standby timeout이 발생했다. 운영 fencing·lease·위험정책은 그대로 두고, SIGKILL 인계 QA의 lease만5초로 조정했다. 정확한 만료/이전소유자 차단 단위시험은 유지하고 실패 시 자식 프로세스를 반드시 정리한다. 관련26개 로컬 PASS.57b01cd의 runtime STOP 수정과는 다른 원인이며 두 실패 CI를 이력에 보존한다.

최종 STOP 우선순위 수정 코드 **57b01cdc945e8184675a4ac33cac979fc09d927c**. d7e5453 CI39036800742에서 초기화가 제한시간을 소진하면 기존 STOP을 FINITE_DEADLINE으로 기록하는 경쟁 조건1건이 재현됐다. STOP 확인을 deadline보다 먼저 하되 제한시간/heartbeat/위험한도를 연장하지 않도록 수정했다. 느린 초기화의 STOP/비STOP 양쪽 회귀를 포함한55개 로컬 시험 PASS. 실패 CI를 삭제하거나 통과로 바꾸지 않았으며 최종 CI는 `work2/ci_receipt.json`에 기록한다.

## 검증·납품

[로컬 테스트 영수증](work2/local_test_receipt.json): 최종 전체 Python736 PASS(44.77초), 변경 관련48 PASS 및 STOP 회귀 묶음55 PASS. 중간 전체729 PASS도 로그에 보존했다. 중간 결과는 최종 코드 전체 테스트와 구분한다. W2/W3 SDK 하이브리드 시험도 새로 통과했다. 실데이터 모델 재학습0,55,800 예측 재생0. 기존 S2 모델·연구 산출물은 보존했다.

원격 첫 코드 CI [39036490329](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/actions/runs/39036490329)는 **4/4 SUCCESS**: trading702+Stage1 29, backend/Next/Chromium 및 ProgramGarden9스크립트. **최종 소스04e46af의 CI [39037347201](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/actions/runs/39037347201)도4/4 SUCCESS**: trading707+Stage1 29=736,backend245,Next66/typecheck/build,Chromium8,ProgramGarden9스크립트. 커밋별 결과는 [CI 영수증](work2/ci_receipt.json)에 커밋별로 기록한다. Windows PowerShell 실행, 실제 LS 추가 수집, 실제 Gold 및 최종 영속 호스트 시험은 여전히 NOT_RUN/BLOCKED다.

[10/18 실행·이관 절차](WORK2_LOCAL_REPRODUCTION_AND_PG_TRANSFER_2026-10-18.md), [체크포인트](CHAT_CONTINUITY_CHECKPOINT_2026-10-17_WORK2_8_GATE.md). 대용량 원본·개인정보·키·Telegram 세션은 GitHub에 올리지 않는다. 변경20개 코드 파일의 SHA는 [구현 manifest](work2/implementation_manifest.json)에 고정했다. 새 공개 원문·실행 로그·해시 목록은 별도 검증 ZIP으로 제공한다.

`execution_permitted=false`, 승인 모델/전략0, 실계좌/DEMO 계좌 조회0, 외부 주문·취소·정정0. 시장 데이터와 공개 문서 수집은 계좌 접근이 아니다. 클라우드 배포·결제0, `CLOUD_HOSTING_PENDING_COUPON`.10/19 자동 활성화도 금지 상태로 유지한다.
