# Work S0–S4 최종 수용 보고 — 2026-10-17

S0–S4 전체 100%는 **미충족**이다. 실제 MNQ 재학습·저장 모델 재생·숫자 뉴스 처리·가상 전략·장애 복구 코드는 실행했다. NQ 원천/권한, LS 공식 봉 시각, 실제 뉴스, 최종 영속 호스트 증거는 만들어내지 않았다. **운영 승인 모델·전략 0개, `execution_permitted=false`, `G_INT3=BLOCKED` 유지.**

- 시작 HEAD `cb1d41a1cd343df3d8b6be34f5863ba692aff34a`; 기본 코드 커밋 `61bc43cea088762ca770ba13671ab444e64fa392`.
- 최종 검증 코드 `ef767883dce1b8e3b96cb549e091477782036ace`, [CI39030715904](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/actions/runs/39030715904) **4/4 SUCCESS**. [변경 코드23개·해시](s04/code_changes_manifest.json).
- 작업 브랜치 `axis-s0-s5-evidence-hardening-20261017`, [Draft PR #4](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/pull/4). 보호·팀원 브랜치와 Draft PR #3는 수정/병합하지 않았다.
- [고정 25개 체크리스트 결과](s04/acceptance_results.json), [진척도 산식](s04/progress.json), [CI](s04/ci_receipt.json), [테스트 범위](s04/test_receipt.json).

## 수용률과 전체 진척도

| Stage | 이전 마일스톤 추정 | 현재 필수 게이트 | 검증 수용률 | 판정 |
|---|---:|---:|---:|---|
| S0 매크로·NQ | 70% | 2/5 | 40% | CONDITIONAL: 실제 NQ·롤·매크로 수신 증거 부족 |
| S1 데이터·PIT | 80% | 3/5 | 60% | CONDITIONAL: 공식 LS 시간·특별 세션·롤 미확인 |
| S2 정량 ML | 85% | 5/5 | 100% | PASS: **정의된 연구 공학/재현 게이트**; 수익성·독립 OOS 승인이 아님 |
| S3 뉴스 NLP | 20% | 3/5 | 60% | CONDITIONAL: 숫자 처리·브리지 QA; 실제 뉴스 0 |
| S4 전략·RiskGate | 80% | 4/5 | 80% | CONDITIONAL: 오프라인 검증 통과, 최종 저장소 G-INT3 미해소 |
| S5 독립 OOS | 5% | 준비/실측 1/5 | 20% | 사전등록·54,000개 노출 ID 동결; 실측·예측·정답 0 |
| S6 운영/이관 | 45% | 이번 전체 재심사 없음 | 45% 유지 | **기존 추정치 승계**; 데스크톱·클라우드 운영 미검증 |

기존 주관적 마일스톤 추정과 현재 고정 게이트 수용률은 분모가 다르다. S0/S1 수치 감소를 기능 퇴보로, S2 100%를 모델 출시 승인으로 해석하지 않는다. 외부 차단 항목을 분모에서 빼지 않았다.

**S0–S4 고정 수용표 17/25=68%, 동일 Stage 가중 수용률 70%.** 전체 잠정 공학 진척은 가중치 `15/15/20/15/15/10/10`으로 **62.5%**다. S6의 기존 추정 승계가 포함된 혼합 기준이며 엄밀한 전체 수용 확률이 아니다. 전체 Axis 환산은 Axis1(S0) 40%, Axis2(S1–S5 가중) 69.33%, Axis3(S6 기존 추정) 45%다. 주문 허용률은 0이다.

## S0·S1 실제 입력과 QA

원본/기존 연구 파일을 사본 추출해 사용했고 원본 SQLite 해시는 전후 동일하다. 기존 LS 틱 실험이나 54,000분봉 재수집을 반복하지 않았다.

| 입력 | SHA256 / 범위 |
|---|---|
| LS 원본 SQLite | `ce2abc14dc4abb96b4ed2563f7b4f9973707bdb309757f1da8ad13683287193f`, 54,000행 |
| Stage1 기존 ZIP | `5ab062873111659042cb4c6ce44540b469457756591ab6a31036a78614827329` |
| R1 기존 ZIP | `950474baa0a22c2820aa1afb1daf0240f789e4d45bda90ea5f745a2627e828e1`, manifest 226개 전수 검증 |
| R1 개발 특성 | 4,301행, 데이터 해시 `55f685e4c1a6bb2e1247e166833ab267af1e27bc983b840b01883df6ceec572c` |
| Stage1 인정 후보 | 31,809행, 2026-09-14 05:00 UTC–2026-10-15 06:19 UTC |

- 후보 31,810행에서 수집 당시 미완성 1개를 제외했다. 수정 충돌 5개, 저유동성 기준 전 22,181개 제외 및 경계 30곳/31세그먼트를 유지했다.
- 원본 가격·거래량 불일치, OHLCV·틱 크기 오류 0. 통상 세션 템플릿 완전 세션 21개는 공식 특별 세션 인증이 아니다.
- 완료봉 `1/5/10/15/60분 = 31,809/6,356/3,175/2,116/528`. 집계는 세그먼트 외에도 세션·월물 경계를 독립 검사하고 중복/역순을 거부한다. 일/주·MA200의 공식 충분 이력은 미확보다.
- CPI 공개 보관본 18개 vintage/observation 행, 실제 특징 2개, 결합 셀 63,618개, 미래 참조 0. **발표+60초 버퍼**이며 과거 시스템 최초 수신을 입증하지 않는다. 18행을 18개의 서로 다른 뉴스/발표 사건이라고 세지 않았다.
- 완성봉/통합 CSV 6개를 서로 다른 출력 폴더에서 두 번 생성해 압축 파일 해시까지 일치시켰다. [입력·출력 해시](s04/source_receipt.json), [재현 검사](s04/source_reproduction.json).
- 실제 NQ 연속 분봉 0. 현재 두 알려진 `.env` 경로/환경에 전용 `LS_DEMO_APP_KEY/SECRET`가 없어 NQZ26/MNQZ26 가격 전용 CLI는 **MISSING_DEMO_MARKETDATA_CREDENTIALS, 외부 시세 요청 0**으로 종료했다. 일반/실계좌 키로 대체하지 않았다. 상품 목록·기간·해상도 entitlement는 확인되지 않았다.
- 신규 `evidence/ls_marketdata.py`는 고정 OAuth/o3105 시세 경로만 사용한다. NQ는 분석 전용, MNQ는 실제 월물로 구분한다. 단발 snapshot은 실시간/연속선물/독립 분봉 인증이 아니다.

## S2 실제 학습·평가와 회귀 수정

`run_s04_ml_evidence.py`가 동일 원본 WFO fold0의 훈련 1,605행·분리 교정 200행으로 Ridge/Logistic/LightGBM/XGBoost × 5/15/60분 **12개를 실제 재학습**했다. 내부 시간순 튜닝·train-only 전처리·purge/embargo·교정은 기존 학습기를 재사용했다. 12개 모두 원래 fold0 모델 해시와 정확히 일치했다. 원본 모델은 덮어쓰지 않았다.

CFA8 72개와 기술지표 기준선 72개 저장 outer 모델을 6 WFO 블록, 동일 2,325시점/모델에서 재생했다. 총 **55,800개 고유 모델·시점 예측**의 지표가 원래 보고서와 일치했다. 새로 저장/재로딩한 모델과 원래 모델의 실제 CodeNode **24건**도 정확히 일치했다. 기존 정적 fixture PG 회귀와 별개다.

최근 기본 시각 검사가 **10월 수집 백필을 9월 연구 판단에 쓸 수 없다고 거부**하는 실제 회귀를 발견했다. 기본 `core_predict`는 계속 늦은 수신을 거부한다. 별도 `research_predict`만 명시된 회고 availability basis/status에서 실제 늦은 백필 수신을 보존하여 연구를 재생한다. 관측·발표·가용 시각의 미래 참조는 이 경로에서도 거부한다. 결과는 계속 RESEARCH/non-PIT/미승인이다. W1과 오프라인 W2/R1 연구 호출만 이 경로에 연결했다.

또한 연구 입력 로딩에서 **각 특징 내용의 해시·MNQ 월물·행 시각·유일성/정렬**을 재검사한다. 주장된 feature hash 문자열만 믿고 학습하는 것을 막는다.

| CFA8 모델 | 기간 | 비용 1배 순손익 USD | 2배 | 4배 |
|---|---:|---:|---:|---:|
| ridge | 5分 | -2731.50 | -5929.50 | -12325.50 |
| logistic | 5分 | -1055.00 | -3074.00 | -7112.00 |
| lightgbm | 5分 | 296.00 | -1420.00 | -4852.00 |
| xgboost | 5分 | -691.50 | -2143.50 | -5047.50 |
| ridge | 15分 | -2390.00 | -4322.00 | -8186.00 |
| logistic | 15分 | -2551.50 | -4120.50 | -7258.50 |
| lightgbm | 15分 | -1429.50 | -2881.50 | -5785.50 |
| xgboost | 15分 | -2600.00 | -3986.00 | -6758.00 |
| ridge | 60分 | -1837.00 | -2434.00 | -3628.00 |
| logistic | 60分 | 656.50 | 68.50 | -1107.50 |
| lightgbm | 60分 | -2370.50 | -2922.50 | -4026.50 |
| xgboost | 60分 | -413.00 | -995.00 | -2159.00 |

위 표는 중복 보유를 피한 연구용 close-to-close 비교이며 B+ 체결 성과와 동일하지 않다. 기술지표 기준선, MAE·방향 정확도·Brier·90% 구간 커버리지·MDD·CVaR·회전율은 [ML 표](s04/ml_summary.json)/[기준선](s04/technical_baseline_summary.json)에 기록했다. NO_TRADE/단순 모멘텀을 동일 구간에서 다시 계산했다. CFA60분 Logistic의 2배 소폭 양수는 4배에서 손실이며 독립 검증이 아니다.

24개 기술지표/CFA 후보의 비용2배 fold-sign 진단에 Holm 보정을 적용해 유의 후보 0개다. 인접 fold가 독립이라는 보장은 없어 이를 검증된 통계적 유의성이라고 주장하지 않는다. 과거 966개 holdout 및 이미 노출된 2,325 WFO는 새 독립 평가로 사용하지 않았다. 신규 NQ/news ablation은 UNAVAILABLE이며 모델 채택은 **INSUFFICIENT_EVIDENCE**다.

## S3 Gold·뉴스 수치화

Gold HEAD `63db5c540d0aab64505fc61ce447ce2143c4380a`의 Prisma NewsItem, normalize, dedup, events를 읽기 전용 확인했다. 기존 bridge/exporter를 재사용하고 `news_bridge/numeric.py`를 추가했다.

- 원문 ID·본문 해시와 Gold 분류·저장·복구·정정 가용 시각에 묶인 수치 인터페이스를 연결했다. 원문·키·세션은 결과/GitHub에 싣지 않았다.
- 명시적 actual/expected/consensus 숫자와 단위·근거 span, 사건 분류, 모호한 복수 숫자, 제목/본문 숫자·부정 충돌, 지연·정정·결측을 검사한다. 점수는 확률이 아니며 거래 판단은 NO_TRADE다.
- bridge correction/dedup 회귀 및 숫자/Gold 경계 테스트는 **합성 QA**다. 금융 NLP 전체 학습·실제 추출 정확도 인증은 하지 않았다.
- 허가된 실제 Gold export를 현재 알려진 로컬 경로/환경 및 파일 검색에서 확보하지 못했다. 이는 Gold 서버 자체에 뉴스가 없다는 뜻이 아니다. 실제 뉴스 행·뉴스 반응·뉴스 모델 학습은 모두 0이다.
- 별도 `reaction_labels`는 1/5/15/30/60분 완료 MNQ 경로, 성숙 시각, 세그먼트·월물·공백을 검사한다. 실제 CPI 공개 3회에 대한 15개 행 중 현재 조건부 MNQ 구간에서 5개만 유효했다. 이것은 **뉴스 최초 수신 반응이 아니라 CPI 발표+60초 연구 라벨**이며 입력 특징으로 넣지 않는다.

## S4 손익·위험·영속성·유한 실행

[37개 전략 실험](s04/strategy_summary.json)을 원래 저장 모델로 재실행했다. TREND/BREAKOUT/PULLBACK/MEAN_REVERSION/NO_TRADE/포트폴리오를 비교했고 EVENT는 실제 뉴스 부재로 UNAVAILABLE이다. 연구 가상 체결은 계좌 주문이 아니다.

- 고정 포트폴리오 동일 55거래 경로 비용 1/2/4배 순손익 **−97/−262/−592 USD**. 비용을 변경해 후보 선택도 다시 계산한 별도 경로는 2배 22거래 −71.5, 4배 3거래 −57.5다. 두 종류 스트레스를 혼동하지 않는다.
- MNQ $2/point, SHORT 부호, 수수료/슬리피지, 정수 계약수, E0 −6% SOFT_PAUSE/−10% HARD_LOCKOUT, stop-first/TP/부분체결/UNKNOWN/중복/C+·대사·fencing 회귀 통과.
- W2 강제 종료 **58/58**, 추가 오류 **15/15**, W3 checkpoint/commit 등 종료·소유권 인계/2writer **9/9** 재검증 통과. [W2](s04/w2_fault_receipt.json), [W3](s04/w3_fault_receipt.json).
- W3 영속 원장에서 실제 저장 모델 기반 **20시점 유한 재생**을 새로 수행했다. 입력 부재·미승인 상태에서 전부 NO_TRADE, 주문·체결 0, 최종 STOPPED. [영수증](s04/finite_receipt.json). 기존 W3 3회 전체 2,325시점 성공은 기존 증거로 재사용하며 새 성공 횟수에 더하지 않았다.
- Work `/tmp`와 작업 경로는 같은 overlay다. 이를 독립 영속 볼륨/최종 Windows 호스트 검증이라고 하지 않는다. 역사적 W1/W2 손상 원인 미확정, 최종 신뢰 볼륨·24h soak 미확보로 **G-INT3 BLOCKED** 유지.

## 테스트·CI와 남은 차단

[코드61bc43c CI39030166313](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/actions/runs/39030166313) **4/4 SUCCESS**: 거래675+Stage1 29=704, backend245, Next66/type/build, Chromium8, PG 기존9개 스크립트. 실제 모델 PG24건은 별도 Work 실행 증거다. 후속 사전등록/통계 진단을 포함한 최종 코드 ef767883의 CI39030715904도 **4/4 SUCCESS**: 거래676+Stage1 29=705, backend245, Next66/type/build, Chromium8, PG9개 스크립트. 최종 문서 전용 납품 커밋은 코드 해시를 바꾸지 않는다.

로컬에서는 거래+Stage1 전체703개 후 신규 Gold 경계/다중검정 테스트를 추가 검증했다. API243개는 통과했고 Git 이력 의존2개는 부분 소스 복원 환경에서 실행 불가였으며 원격 fresh checkout245개가 통과했다. Next 최초 외부 node_modules symlink 빌드 오류는 로컬 파일 배치로 해결했다. 로컬 Chromium 다운로드는 일반/작은 headless ZIP 모두 손상으로 실패했으므로 로컬 브라우저 PASS로 바꾸지 않았다. **원격 CI Chromium8개는 실제 성공**이다. 첫 백필 연구 실패 로그와 수정 후 결과도 별도 데이터 패키지에 보존한다.

외부 차단 해소 순서:

1. 기존 LS 전용 시장데이터 키를 허가된 실행 환경에 제공해 가격/차트만 확인. 계좌 조회 금지. 실제 NQ 상품 응답·분봉 범위, 공식 봉 시간/세션/롤 근거를 별도 검토한다.
2. Gold 담당자의 허가된 NewsItem 원문/수신·정정 내보내기. 기존 read-only SQL/JSON exporter → body hash 검증 → numeric adapter. 키/Telegram 세션은 전달하지 않는다.
3. 최종 WSL2 영속 볼륨에서 W3 반복 재생/장애/백업복원/장기 관측. 기존 DB를 지우거나 잠금을 재설정하지 않는다.
4. 봉인 이후 새 미노출 실제 분봉·선행 예측·성숙 라벨 확보. 이전 데이터로 독립 검증을 대체하지 않는다.

## S5·10월18일 이관

전체 raw 54,000 시각의 canonical 노출 ID, 12개 연구 모델 파일 해시, 특징/위험/전략/평가 프로토콜을 봉인했다. [Forward 준비 영수증](s04/forward_receipt.json). 실제 관측·예측·성숙 라벨 0; 로컬 파일 봉인을 외부 공증이라고 하지 않는다. 계좌 API/백그라운드 수집/주문 활성화를 하지 않았다.

[재현 CLI·환경](S04_REPRODUCTION_AND_PG_TRANSFER_2026-10-18.md)에 Windows/WSL2 복사·설치·검증·유한 실행·상태/복구·중단/롤백 순서를 제공한다. 클라우드는 `CLOUD_HOSTING_PENDING_COUPON`, 호스팅/데스크톱 실운영은 미검증이다. 10월19일 자동 활성화는 없다.


최종 별도 데이터 패키지 `CME_S0_S4_Offline_Evidence_2026-10-17.zip`: 45,556,152bytes, SHA256 `7ab64c28706dba8a5772951bedf05d238a4204764f941f859100a47f082e7c58`, manifest272항목. [패키지 식별](s04/package_identity.json), [패키지 DB 사본 재검사](s04/package_sqlite_readback.json). 정지한 forensic DB/WAL/SHM을 함께 보존했고 분리된 사본3개 integrity=ok. 장애 주입 파일에는 의도된 손상/차단 상태가 포함되므로 운영 원장으로 자동 복원하지 않는다. 대용량 원본/모델 데이터는 GitHub에 올리지 않았다.
