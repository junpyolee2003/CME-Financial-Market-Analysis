# Work 3 — 실제 LS 입력 통합 및 잔여 7개 게이트 최종 판정

**고정 25개 중 18 PASS / 7 BLOCKED_EXTERNAL, 이번 Work 증가 0개.** 실행·검증 가능한 연구 입력과 이관 산출물을 추가했지만, 외부 증거를 코드 시험으로 대체하지 않았다. S0~S4=3/5·3/5·5/5·3/5·4/5, 체크리스트 72%. 원본 JSON에 남아 있던 이전 집계 68%/가중70%는 현재 18개 상태에 맞게 72%/73.75%로 바로잡았다. 이 산술 수정은 새 게이트 통과가 아니다.

시작 HEAD `0e0e67cb1023c1283de375d54fdb0e10572a2f56`; 구현 `4ec3e1287f576ace7d3d683f72ba6f85919d27fe` → 최종 코드 **`7b033fe190ec8fe959b3fbb646ba1796148c015c`**. 브랜치 `axis-s0-s5-evidence-hardening-20261017`, Draft PR #4 유지. 원본/팀원 브랜치·모델·실패 DB는 변경하지 않았다. 실제 UTC 실행은 10/17이며 KST로는 일부 검증이 10/18이다. 원본 수집시각을 작업시각으로 덮어쓰지 않았다.

## 1. 실제 구현·실행 결과

| 산출물 | 실제 결과 | 범위/판정 |
|---|---|---|
| 첨부 ZIP 및 3 JSON 직접 검증 | ZIP 170,999 bytes, NQZ26 3,600, MNQZ26 360, 동일 제공자 시각 360쌍; 전체 파일·레코드·정렬 해시 일치 | PASS: 전달된 바이트와 구조. 공급자 서명/공식 시계 인증 아님 |
| 기존 MNQ 읽기 전용 연결 | 보존된 31,809 + 새 360 = **32,169행**; 가설 UTC 정렬에서 NQ 1분 대응 **1,694개** | 탐색 연구 사용 가능. 360개 직접 같은 제공자 표기 시각과 1,334개 기존 가설 UTC 대응을 구별 |
| NQ 완료봉 집계 | 1/5/10/15/60분 = **3,600/720/360/240/60** | 가설 END 시각 아래 완성, 공백/월물 혼합·오래된 특징 이월 차단 |
| 새 MNQ 완료봉 집계 | **360/72/36/24/6** | 과거 단일 Z26. 일봉/주봉·일봉 MA200 충분 이력 없음 |
| 매크로 연구 결합 | 기존 실제 CPI 발표 이벤트 18개·특징 2개, 64,338 비결측 셀 | 발표 이력 연구. 과거 시스템 최초 수신을 인증한 PIT가 아님 |
| 엄격 수신시각 경로 | 사용 가능한 새 NQ 특징 **0셀**, 마스크 유지 | PASS: 늦게 받은 과거 데이터가 당시 입력으로 누출되지 않음 |
| 결정 입력 게이트 | 새 MNQ 360시점 **360 NO_TRADE** | 기존 input_gate 재사용; 모델 학습·승격 없음 |
| 기존 B+ + W3 + FakeBroker | 실제 새 5분 가격 **72회, 전부 NO_TRADE**, 주문/체결 0 | 기존 엔진·위험 체계의 결측/미승인 차단 통합. 모델 예측 성능 시험 아님 |
| 원장·복원 | E0=100,000 유지, 물리/헤더 40페이지, 감사 2,613건/미종결 TX 0, 스냅샷·복원 상태 일치 | Work overlay 한정. WSL2/ext4·재부팅·24시간 증거 아님 |
| ProgramGarden SDK 2.6.5 | 실제 원본 provenance의 처음/중간/끝 **3/3 동일 출력**, 기존 하이브리드 회귀 **5/5** | broker node/credential 0. 검증한 JSON 3개 별도 패키지 제공. 데스크톱 실제 import 미확인 |
| 반복 재현 | 최종 독립 출력 디렉터리 2개 전체 산출 해시 동일 | 학습/기존 55,800 추론 재실행 0 |

출력 식별 해시 `ce17321ccad7d21be87d1227c806a4f41d3d0ba267c5535d38f0b118f57132a1`, 360 게이트 해시 `e00ec671debc49b27388ebd24938a2641783a4828eb6afac00651f3b60ce438f`. 전체 파일별 해시는 [데이터 영수증](work3/market_integration_receipt.json), [반복 재현](work3/reproducibility_receipt.json), [원본 불변성](work3/input_immutability.json), [15개 코드 파일 해시](work3/code_manifest.json)에 있다. 원본 SQLite SHA `ce2abc14dc4abb96b4ed2563f7b4f9973707bdb309757f1da8ad13683287193f` 그대로다.

## 2. 실제 공식 자료 감사

고정된 공식 URL 11개를 읽기 전용으로 수신해 요청/수신 UTC와 본문 SHA를 기록했다. **HTTP200 10개, 특정 H15 날짜 URL404 1개**. 이 404를 H15 전체 접근 불가로 일반화하지 않는다. [공식 수신 영수증](work3/official_public_receipts.json).

- [CME 주가지수 롤 일정](https://www.cmegroup.com/trading/equity-index/rolldates.html): 공식 2026 표에서 9월 관행 롤 9/14·만기 9/18, 12월 롤 12/14·만기 12/18 등 4분기 일정 파싱. 관행 롤은 실제 LS 연속선물 구성 월물/가격 보정 규칙이 아니다. 이번 원본은 모두 Z26이고 관측 롤 0개다.
- [CME 거래시간](https://www.cmegroup.com/trading-hours.html)과 [10/12 결제시각 PDF](https://www.cmegroup.com/tools-information/holiday-calendar/files/2026/columbus-day-holiday-settlement-times-2026.pdf)는 범위를 구분했다. BrokerTec 휴장과 결제시각은 MNQ Globex 거래 세션 증거로 수용하지 않는다. 한국어 제품 페이지의 16:15~16:30 ET 중단 표기와 현재 제품별 일정의 정합성은 미해결이다.
- LS 공개 o3103 카탈로그와 이전 공식 필드 가이드의 `현지시간`/`시차` 표기만으로 START/END·현지 zone·`timediff=-14` 의미를 임의 확정하지 않았다. 새 NQ의 61분 차이 공백 2개는 Chicago END 가설 아래 16:00→17:01에 대응한다. DST 전후 UTC 변환 회귀는 통과했으나 LS 공식 시간 인증으로 승격하지 않았다.
- [BLS 9/4 고용](https://www.bls.gov/news.release/archives/empsit_09042026.htm), [BLS 10/2 고용](https://www.bls.gov/news.release/archives/empsit_10022026.htm): 발표 12:30 UTC, `USDL-26-1435`/`USDL-26-1549`를 각각 확인했다. 관측 월별 고용 변화와 이전 발표값→개정값의 산술 일치 등 **6개 사실**을 추출했다. 월과 빈티지를 보존하고 미래 개정치 덮어쓰기를 차단했다.
- [FOMC 9/16 성명](https://www.federalreserve.gov/newsevents/pressreleases/monetary20260916a.htm): 명시된 EDT 발표시각 18:00 UTC, 목표 범위 하단/상단 **2개 사실**을 추출했다. 예상치/서프라이즈는 자료가 없어 null이다. 이번 실제 수신은 10/17이며 과거 첫 수신이 아니다. [8개 사실 및 시점별 감사](work3/macro_vintage_receipt.json).

## 3. 남은 7개 판정과 정확한 해소 입력

| Stage / 게이트 | 이번에 끝낸 독립 작업 | 아직 필요한 증거 / 판정 |
|---|---|---|
| S0 계약·롤·세션 | 실제 3,600/360 연결, 360 직접 쌍/1,694 가설 대응, 공식 롤 표, 문서 범위 음성 시험 | LS 실제 연속 체인/보정/롤과 제품·날짜 세션 및 시계 인증. **BLOCKED_EXTERNAL** |
| S0 매크로 시점·빈티지 | 18 CPI 이벤트 연구 결합, 2 NFP 빈티지·FOMC 8개 사실, 수정 산술/미래 차단 | CPI/NFP/FOMC/금리의 과거 최초 수신·완전한 개정 이력·필요한 당시 컨센서스. **BLOCKED_EXTERNAL** |
| S1 LS 봉 시계 | 실제 원본 시각·수신 유지, 가설 정렬/완성봉/지연 음성 시험 | 공식 o3103 START/END·zone·timediff 정의. **BLOCKED_EXTERNAL** |
| S1 DST·특별세션·롤 | 봄/가을 변환, 공백 보존, 거래소 롤 일정 및 문서 종류 검증 | 제품·날짜별 특별 세션과 실제 롤·LS 시계 대조. **BLOCKED_EXTERNAL** |
| S3 허가된 Gold 원본 | gold `63db5c5` 읽기 전용 코드·152개 트리 항목/접근 경로 확인, 실제 export 어댑터 | 허가된 실제 NewsItem/Event 또는 bridge 내보내기. 접근 가능한 실제 뉴스 **0행**. **BLOCKED_EXTERNAL** |
| S3 실제 뉴스 반응 | 실제 MNQ360을 1/5/15/30/60분 반응 어댑터에 전달, 결측·합성 구분 시험 | 원래 게시·수신·수정·중복 정보를 가진 실제 뉴스와 겹치는 가격 경로. 실제 반응 **0행**. **BLOCKED_EXTERNAL** |
| S4 목표 영속 호스트 | 실제 가격 72회 엔진·복원, 기존 장애 회귀, WSL2 호스트 실행기와 사전 차단 | 실제 Windows/WSL2 ext4 접근 및 측정된 장기 시험. 목표 DB 실행 **0회/soak 0초**, 24h false. **BLOCKED_EXTERNAL** |

`OR_EXPLICIT_BLOCK`라는 ID가 있어도 실제 자료 부재를 PASS로 세지 않았다. 현재 호스트는 overlay `0:27`; `/tmp`를 독립 영속 저장소로 세지 않았다. G-INT3 및 기존 W1/W2 원인 미확정 상태를 유지한다. [25개 전체 판정](s04/acceptance_results.json), [증가분](work3/acceptance_delta.json).

## 4. 테스트·실패 이력·CI

새 Work3 테스트 22개 통과: ZIP/JSON/레코드/정렬 변조, 가격단위/OHLC/정정/계약 혼합, 최초 관측 수신 보존, 미래 특징/오래된 상위봉/공백, 매크로 빈티지·수정·발표 zone, 문서 종류/거래소 혼동, 24h 요청과 실제 STOPPED 구분, 실제 기존 엔진/FakeBroker 및 합성 뉴스 분리.

최종 로컬/원격 수치와 실행 URL은 [테스트·CI 영수증](work3/ci_receipt.json)에 확정 기록한다. 원격 CI는 Stage1, Python 안전·W2 58+15·W3 9 장애, API/backend, Next.js 테스트/타입/production build, 실제 Chromium 8개, 기존 ProgramGarden 9개 스크립트를 실행한다. 이 CI가 실제 Windows·클라우드·Gold 수신·시장 수익성을 인증하는 것은 아니다.

최초 로컬 부분 소스 복원에서 API/calendar 모듈 누락으로 수집 오류 및 753 PASS/1 FAIL이 있었다. 동일 HEAD 원본 파일을 복원한 뒤 전체 757 PASS였고, 마지막 명시적 lock 시험을 추가한 최종 결과는 CI 영수증에 따로 기록한다. 실제 Fake 엔진 실행기 초안은 기존 결정 스키마를 잘못 가정해 2회 중단했고, `selected_strategy=null`/`side=FLAT`인 기존 NO_TRADE 표현에 맞게 고친 최종 1회가 통과했다. 두 오류는 원장 손상으로 분류하거나 성공 횟수에 합산하지 않았다. [실행 이력](work3/attempt_history.json).

## 5. 진행률과 이관

| 단계 | 시작 | 최종 검증 수용률 |
|---|---:|---:|
| S0 | 3/5 | 3/5 = 60% |
| S1 | 3/5 | 3/5 = 60% |
| S2 | 5/5 | 5/5 = 100% **연구 공학** |
| S3 | 3/5 | 3/5 = 60% |
| S4 | 4/5 | 4/5 = 80% |
| S5 | 준비 20% | 20% 유지, 실제 독립 Forward 0 |
| S6 | 상속 45% | 45% 유지, 실제 데스크톱/클라우드 미검증 |

전체 혼합 기준 65.5%, Axis1 60%, Axis2(S1~S5 가중) 69.33%, Axis3 상속 45%. 이는 서로 다른 공학 증거를 합친 참고치이며 실제 거래 준비율/수익 확률이 아니다. 운영 승인 모델·전략 **0**, 새 수익성 주장·독립 OOS **0**. 기존 966 holdout/2,325 WFO 재명명·재사용 없음.

[10/18 이관 절차](WORK3_PROGRAMGARDEN_TRANSFER_2026-10-18.md)와 별도 데이터 패키지에는 실제 파생 데이터·3개 검증 workflow·원장/스냅샷·해시/로그를 포함한다. 모델 코드/테스트는 GitHub, 원시/파생 대량 데이터는 별도 전달한다. 유료 클라우드 생성/배포는 하지 않았으며 `CLOUD_HOSTING_PENDING_COUPON`을 유지한다.

**execution_permitted=false, 승인 모델·전략0, G_INT3=BLOCKED, 실계좌/LS DEMO 계좌 조회0, 주문·정정·취소·청산0.** 10/19 자동 활성화 없음. 다음 우선순위는 공식 LS 시계/제품별 일정 증거, 허가된 Gold export, 실제 WSL2/ext4 측정 영수증이다. 키나 Telegram 세션을 다른 환경으로 옮길 필요는 없다.
