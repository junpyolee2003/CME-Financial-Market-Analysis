# 2026-10-17 Work ONE-SHOT — S0~S4 각 100% 목표, S5 전진 준비

## 최우선 사용자 목표와 실행 계약

이번 Work의 **일차 납품 목표**는 **S0 → S1 → S2 → S3 → S4 각각의 구현·연동·재현 가능한 검증을 100% 수용할 수 있는 상태로 마무리**하는 것이다. 이미 확보된 시스템을 다시 구현하거나 작은 패치마다 채팅 보고·전체 CI 대기를 반복하지 말고, 다음 단계로 즉시 이동해 총체적 산출물을 만든다. S5의 독립 OOS 수집·사전등록 코드는 여력이 있으면 같은 실행에서 완료하고 10/18 ProgramGarden 이관 자료를 제공한다. **100%는 서술·희망이 아니라 아래 수용 근거로 심사해야 하며**, 미확인 외부 사실을 임의 인증하지 않는다.

**작업은 코드 수정 + 기존 실데이터 연구 + 오류 수정 + 통합 테스트 + GitHub CI + 실제 Stage 진척 갱신까지 전부 포함한다.** 단순한 계획서·테스트 추가·브랜치 정리만 하고 종료하지 않는다. 사용자는 구현을 세세히 지시할 필요 없이 결과를 검토한다.

### 기준선 (작업 시작 때 최신값 재조회)
- Repo: `junpyolee2003/CME-Financial-Market-Analysis`
- 작업 브랜치: `axis-s0-s5-evidence-hardening-20261017`, Draft PR #4. 시작 기준 HEAD `6ef0795dbaf2309d36b858680ddd0b744a2f0a56` / CI run `39027393741` **4/4 성공**. 시작 때 GitHub 최신 HEAD를 다시 확인.
- 2026-10-17 시작 Stage S0 70, S1 80, S2 85, S3 20, S4 80, S5 5, S6 45, 가중 59.5%. **이는 기존 보고값이지 자동 고정값이 아니다.** Work가 실제로 완료한 개발·실증 산출물과 검증 결과에 따라 올바르게 재산정하라. 정확한 수용률을 확인할 수 없으면 무리한 숫자 대신 충족·미충족 게이트 및 수치 근거를 제출하라.
- 관련 자료: `docs/competition2026/WORK_HANDOFF.md`, `WORK_S0_S5_BULK_HANDOFF_2026-10-17.md`, `AXIS_S0_S5_FULL_COMPLETION_EXECUTION_ORDER_2026-10-17.md`, `S0_NQ_MACRO_ACCEPTANCE_AUDIT_2026-10-17.md`, `r1_sources.json`, `stage1_abc/stage1_decision.json`; 보존 데이터 R1/W1/W2/W3.
- 사용자는 **오늘(10/17) 개발**, **내일(10/18) ProgramGarden 실제 이관**을 계획. Work의 먼저 할 일은 PG 이관 작업이 아니라 S0~S4 완성이다.

## 긴급 실행 방식 — 읽고 바로 개발한다
1. **0단계 (짧게)**: 최신 HEAD·CI·데이터 경로·환경 연결 가능 범위만 확인. 모든 재분석 없이 버그/누락을 Stage별 일괄 체크리스트로 구성. 가동 중인 LS/Gold 정보는 읽기 전용으로만.
2. **1단계 S0 구현·검증 완료**, **2단계 S1**, **3단계 S2**, **4단계 S3**, **5단계 S4**. 의존성 때문에 보조 함수를 참조해도 **Stage 실행 및 종료 보고 순서 변경 금지**.
3. 각 Stage는 코드/데이터 어댑터/검증 테스트/실행 결과/증거를 **한 묶음**으로 완성. 한 결함마다 CI 확인을 반복하지 말 것. 로컬에 현재 원자료가 없으면 GitHub의 이미 확정된 31,809 MNQ 정보로 단정하지 말고 원자료 접근 경로와 읽기 전용 재생을 먼저 검사.
4. 전체 코드/의존성 테스트는 **Stage별 작은 테스트 1회 + 최종 전체 GitHub CI 1회(실패 시 수정 후 재실행)**. 4/4 완료 상태와 실패 로그만 확인. CPU/Work 크레딧을 무의미한 반복 폴링에 소모하지 말 것.
5. 외부 수집 접근이 불가능하다는 좁은 사실이 드러나면 자격증명을 요청해 시간을 낭비하기 전에 기존 export·manifest·데이터 staging을 사용하고, 실증 부분만 차단해 다음 Stage 개발을 진행. **외부 공급자를 새로 찾는 일을 1순위로 삼지 않는다.**
6. **끝나기 전** `docs/competition2026/WORK_S0_S4_FINAL_ACCEPTANCE_2026-10-17.md` 작성, 누가 재현해도 실제 코드/데이터/모델/전략 경계를 확인할 수 있도록 commit, 파일, command, 테스트 수, CI run, source hash, 실데이터 건수를 기재. ProgramGarden 10/18 import 체크리스트 제공. 단순 요약으로 끝내지 말 것.

## S0 (70→100 목표): 매크로·진짜 NQ, 실증 우선
**반드시 기존 LS증권 등록된 해외선물 모의 OPEN API 및 시장데이터 TR 가능 범위부터 확인**. `services/trading/ls_mnq_history.py`(o3103), `ls_mnq_quote_probe.py`, `ls_mnq_ws_probe.py`, `ls_bulk_diagnostic.py`, `ls_auth_probe.py` 및 계약 식별자를 검사. 기존 성공한 **MNQZ26 1m 31,809봉**을 재사용하고 LS NQ vs MNQ 지원은 실제 제공 TR·symbol 목록/응답으로 구분. 다른 상용 공급자를 찾기 전에 LS 지원 가능 범위를 끝까지 확인. **MNQ 가격을 NQ 실물로 위장하면 안 된다**. 라이선스 자료나 공식 API 문서가 필요하면 허용된 공개 문서/기존 산출물로 검증.

- NQ 계약별 1m·5m·10m·15m·60m·일/주, 완성봉, session/CME America/Chicago DST·holiday/특별거래·roll·front-contract·보정 여부, 실제 수신시각/가용시각을 모두 도출. `nq_import.py`, `r1/nq_pipeline.py`, `r1/sessions.py`에 구현된 해시·시간·롤 결함수정 재사용.
- CPI/NFP/FOMC/금리/DXY/VIX/VXN 등 macro 최초 발표·실수신·개정 vintage와 연구용 회고 값을 구분; `services/runtime/reduced_macro.py`의 설명형 현재 FRED 값을 승인된 과거 PIT로 둔갑시키지 않는다.
- NQ+macro→동일 판단시점 hash/provenance→모델·전략 `NO_TRADE` 입력 경계 구성, 누락·미래·지연·roll mismatch 및 first-receipt falsification 테스트, 실제 실행에서 단위·지연·결측 분포 출력.
**완료 수용**: 실제 소스/범위 표, 거래소 시계/월물, 신뢰 가능한 macro release/receipt 증거, 통합 PIT·hash 재현 및 음성 테스트 PASS. 소스 측 미지원은 증거 첨부해 별도로 보고; 단위/역할을 바꿔 100을 만들지 말 것.

## S1 (80→100 목표): LS 실제 MNQ 데이터/PIT
- `docs/competition2026/stage1_abc/stage1_decision.json`상 31,809 1m, 6,356 5m, 2,116 15m, 실제 이벤트18/PIT 2개 특성. `services/trading/ls_mnq_time_gate.py`, `ls_mnq_strict_validation.py`, `ls_mnq_dataset_release.py`, `services/axis2_stage1/pit.py` 분석.
- LS 공식 분봉 timestamp label/timezone/end semantics·DST/holiday/special session·no-trade·volume/zero-bar/duplicate/revision conflict/first-receipt·roll 검사. 실제 샘플과 문서 대조, 수집기/메타데이터 수정, 원본 데이터 오염 없음.
- 1m→5/10/15/60m 완료봉·단절과 월물 세그먼트 전파, 학습용 시점 특성 불변 hash 확인.
**완료 수용**: 실제 LS dataset QA 성적표, 회고/실시간 구분, calendar/roll/time가 확인된 해시 자료, 조건부 승인 해소 여부와 별도 차단 사항.

## S2 (85→100 목표): ML 전량 검증
- 기존 4모델×3 horizon, 훈련/개발/마지막 봉인 평가를 **strict chronological gap/embargo**로 분리. 기존 966 consumed holdout과 R1 2325 WFO를 새 독립 OOS로 재사용하지 않는다.
- 학습/검증 재생, baseline vs models, train-only preprocessing+calibration, 잔차·uncertainty·MAE/accuracy/calibration/turnover, costs 1×2×4×, 1m/5m/15m 국면 성능 및 과대적합/다중가설 정정, 재현 seed/model/source hash 기록.
- `core_ml/learning.py`, `core_ml/portable.py`, `core_ml/exposure.py`, `core_ml/integration.py`; 실제 피처 timestamp/recv/avail/published 일치+누출 결함 및 PG 직렬화 parity.
**완료 수용**: 실제 검증 구간의 모델/기준선 표, 후보 선택 이유, 취약성·fail-closed, 데이터 노출원장, 모델 승인·실행 상태를 분리한 재현 보고서. 기존 성과 부진도 숨기지 않는다.

## S3 (20→100 목표): Gold NLP 실제 통합
- `gold` 브랜치 읽기 전용: NewsItem/Postgres/PGlite 구조와 `scripts/export_gold_news_readonly.sql`, `export_gold_news_to_bridge.py`, `audit_gold_news_bridge.py`, `services/trading/bplus/news_bridge/gold.py`를 재사용. **실제 읽기 허가된 Gold export가 있으면** 기사·수신·분류·정정 이력 원본 유지, 본문·토큰 비공개. 없으면 실물이 있다고 주장하지 않음.
- 기사 유형·중요도·숫자 surprise·본문-제목 충돌·동일기사 cluster·언론사 독립성·correction·rumor·sourcing 품질 QA; headline-only 방향성과 상승확률을 혼동 금지. 닫힌 리뷰 셋/결측 테스트.
- 뉴스 발행/first receipt/수정 시각을 LS MNQ 이벤트 이전에만 붙여 가격반응 1/5/15/30/60분 study, 유출/정정 방지, EVENT 전략에 `NO_TRADE` 연동.
**완료 수용**: Gold 실제 출처 숫자, 사건/정정/중복 소스 감사, 추출 정확도 및 이벤트별 가격반응의 실측 결과, 해당 자료 접근 불가 시 구체적 차단 위치. 종이 NLP fixture만으로 실데이터 S3=100% 승인 금지.

## S4 (80→100 목표): 전략 + RiskGate + 보존 복구
- 기존 W1 SHORT 부호 수정 이후 net PnL, fill slippage/fees/commissions/multiplier = CME MNQ 정확단위, 1×2×4× 비용 시나리오; "TREND/BREAKOUT/PULLBACK/MEAN_REVERSION/EVENT/NO_TRADE" 후보를 현실적인 시간·세션·진입/청산과 연결.
- E0 loss budget -6% soft/-10% hard, exposure/stop-first/TP/partial fills, 주문 없는 시장 미수신·뉴스 불명·SL/TP 충돌·계약변경·일일주간 중단, crash recovery·fencing/SQLite durability, 일관된 shadow NO_TRADE, protective logic 모델 이전 실행.
- `services/trading/bplus/w1`, `w2`, `w3`, `engine.py`, `policy.py`, `risk.py` 실코드와 tests, ProgramGarden SDK CodeNode parity. 외부 주문 0, read-only QA.
**완료 수용**: 재생된 포지션/비용/PnL/위험 보고, 실패 주입·재기동·중복주문 차단·stop-first 우선/kill-switch 증거, integrated gate pass/blocked 판정, CI PASS. **비승인 전략을 100%라는 명목으로 주문가능 상태로 바꾸지 않는다.**

## S5 (후속 마무리): 독립 OOS 준비
S0-S4 뒤 `scripts/s5_preregister.py`, `quant/s5_evidence.py`을 재사용하여 데이터 시계/노출/동결 검사와 Work→ProgramGarden forward collector 인계 완성. 같은 LS API에서 사전 정책 봉인 이후 도착하는 미노출 진짜 1m만 final OOS 채점. 아직 오지 않은 주말·미래 시세 조작 불가. 모델·전략 승인과 실주문 활성화는 별도 결재.

## 보안과 실행 경계
- 사용자 별도 승인 없이 **실계좌·모의계좌 조회, 주문/취소/청산/정정/입금, 클라우드 배포, 구독/유료 구매 금지**. 공개 API 문서 및 **사용자 승인된 읽기 전용 시장가격·차트 자료**는 가능한 범위에서 활용. 인증 필요하더라도 키/토큰 출력·GitHub push 금지. 사용자 PC에만 있는 로컬 env/DB에 Work가 접근할 수 없으면 파일·export 인터페이스를 준비하고, 접근 불가라고 명시.
- `execution_permitted=false`, `approved_models=0`, `approved_strategies=0`, `G_INT3=BLOCKED` 등 승인 없이 절대 우회 금지. 기존 R1/W1/W2/W3 archive/receipt 수정·재채점/기존 GitHub Draft PR #3 merge 금지; `gold` 브랜치 쓰기 금지.
- 각 진행률은 **기능 구현 / 데이터 적격성 / 실증 검증 / CI** 네 상태로 산출. 하나라도 실제 증거가 없으면 해당 검증항목의 PASS를 꾸미지 말고 BLOCKED/N_A 명시. 최종 Stage 숫자를 산정할 때 어느 항목이 왜 포함·제외됐는지 표기. 수치 동결 59.5%는 금지; 반대로 산출물 없는 임의 상향도 금지.

## 최종 납품 — 실행 종료 조건
하나의 Work 실행 안에 다음을 끝내라.
1. S0-S4 stage별 실제 변경 파일·작동 결과·테스트/CI·실데이터 사용 범위를 보고.
2. 최신 commit SHA, 보호 Draft PR 링크, 독립 출력 경로, artifact hash, stage별 전체 수용 조건 체크리스트.
3. `docs/competition2026/WORK_S0_S4_FINAL_ACCEPTANCE_2026-10-17.md` 기록; **개발100/실증 미완료**를 구분하되 가능한 범위를 끝까지 시도. S0-S4 전반 모두 누락 없이 완료 판정.
4. 10/18 Windows ProgramGarden/WSL2 이관 패키지와 순차 dry-run/health/rollback/NO_TRADE·비밀키 비노출 점검.
5. 최종 현황을 이미지와 동일한 S0~S6 **진척률 막대**와 전체 가중률로 출력. **단위 테스트를 통과했다는 사실만으로 Stage 100% 간주 금지**. 실제 테스트를 수행하지 않은 것은 명시적으로 미실행 처리.

**사용자에게 작업 방법을 되묻지 말고 즉시 코드 개발을 실행하라. 다만 보안/계좌/구독/배포 권한 추가가 실제로 필요할 때만 요청한다.**
