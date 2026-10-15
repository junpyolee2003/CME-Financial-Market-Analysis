# Work 실행 지시문 — CME Axis 2 Stage 2 B+ 구현
작성: 2026-10-16 KST. **인계 준비 문서이며 Work가 실제 실행했다는 증거는 아님.**

## 목표 및 브랜치
GitHub 비공개 저장소 junpyolee2003/CME-Financial-Market-Analysis, `competition-mnq-2026` 브랜치에서 **사용자가 확정한 B+ AI MNQ 전략을 실제로 구현하고 검증**하라. 단순 계획서·TODO·감사 보고서로 끝내지 말고 가능한 범위 내에서 실제 코드 수정 → 테스트 → 고장 수정 → GitHub CI → 커밋까지 진행하라. 기존 코드를 최대한 재사용하고 freeze된 연구 산출물과 NASDAQ100 브랜치를 보존하라.

## 반드시 먼저 읽을 파일
1. `docs/competition2026/CHAT_CONTINUITY_CHECKPOINT_2026-10-16.md`
2. `docs/competition2026/AXIS2_STAGE2_BPLUS_DECISION_SPEC_2026-10-16.md` (**사용자 확정 설계 상세 및 T01~T15 수락 테스트 목록, 핵심 요구사항의 우선 출처**)
3. `docs/competition2026/WORK_HANDOFF.md`
4. `docs/competition2026/AXIS2_STAGE1_ABC_FINAL_2026-10-15.md`
5. `docs/competition2026/IMPLEMENTATION_REPORT.md`
6. `docs/competition2026/decision.schema.json`
7. 해당 보고서가 참조한 현행 서비스·기존 테스트·ProgramGarden 스키마/코드.

## 구현 범위 (반드시 코드/테스트로 연결)
**A. 3계층 AI + NQ/MNQ 데이터 책임:** 구조적 매크로, 전술적 시장, 뉴스/이벤트 분석을 규격화된 snapshot으로 통합. NQ **연속선물**은 시계열/차트 분석, 매매·보호 주문은 **실제 거래 MNQ 월물** 사용. 만기/롤 보정/시간정렬/절대가격 변환 실패 시 거래 거부. 주봉, 일봉 MA20/50/100/200·BB·피보나치·추세선·거래량·MACD, 1h/15m/10m/5m/1m 중 **5m 중심**. 실제 데이터/PIT 부족시 없는 지표나 예측값을 꾸며내지 말 것.

**B. 신호·이벤트·되돌림:** 지표 가격 접근/터치는 즉시 관찰, 신규 일반 진입은 승인된 정책별 완성 5분봉 **1~3개**와 변동성 버퍼/무효화 판정. 30일 상세 이벤트 시나리오 + 2~3개월 구조적 전망 데이터 구조; 과거 PIT 이벤트 백테스트와 미래 가상 스트레스 테스트는 분리. 급등락 후 되돌림은 충동적 포지션 청산 근거가 아님. 그러나 사전 확정된 Hard Stop, 최종 Hard TP, 승인된 조기 청산, 계좌 긴급 위험처리는 지연하거나 AI가 변경하지 못함. 별도 검증된 빠른 이벤트 진입만 예외로 연구.

**C. 전략 라이브러리와 승인 상태:** TREND, BREAKOUT, PULLBACK, MEAN_REVERSION, EVENT, NO_TRADE 후보 생성. G0~G5 연구/PIT/OOS/스트레스/Shadow 통과한 승인 버전만 최종 주문 후보. LONG/SHORT 모델 충돌 자체는 자동 NO_TRADE 이유가 아님; 각 후보의 승인된 비용차감 기대효용·불확실성·위험을 비교하여 유리한 적격 전략을 평가. 승인된 기대우위가 없거나 위험/데이터 불적격이면 NO_TRADE. 동일 방향 중복/상관 및 반복 signal/setup 사용 방지.

**D. 주간 최소 거래 2회:** 사용자 제공 대회 화면 `주당 2회 이상 매매 필수`, 성적은 수익률·MDD 종합. Weekly Compliance Governor는 **실제 인정 체결**을 카운트하고 주초부터 2회 목표를 선제 관리, 부족시 다른 안전 적격 전략 중 상대적 최우위의 거래기회를 우선 평가. 정확한 신규 진입/청산/부분 체결 집계 정의와 주간 경계, 순위 결합식은 공식 확인 후 활성화. 절대로 안전 게이트를 우회하여 2회 실적 강제 생성하지 말 것.

**E. 동적 손절·익절·위험 예산:** 현재 순자산 대비 연구 후보 **0%, 0.05%, 0.10%, 0.15%, 0.25%**; 더 높은 **0.35%, 0.50%**는 별도 강화 표본외 승인이 필요. 이 숫자는 연구 후보, 현재 운용 허가가 아님. 구조적 stop/target 가격을 먼저 검증, MNQ $2/pt, 비용·불리한 체결·증거금·현재 포지션 및 미결 주문을 포함하여 정수 계약 수를 계산; 0계약이면 NO_TRADE. E0=초기 대회 순자산으로 고정; -6% SOFT_PAUSE(조건부 재개 상태기계), -10% HARD_LOCKOUT(신규 주문 거절/긴급 위험 처리), 실제 갭 위험. 손절 폭 확대, 트리거 후 익절 목표 상향 이월, 원장 초기화, 마틴게일 금지. 기존 v1 decision.schema quantity max=1을 명시적 새 버전으로 변환하고 다계약 전체 주문/보호 청산 테스트; 기존 차단 우회 금지.

**F. 전략 성능 감시:** G0~G5 자동 테스트; 비용 포함 순성장·CVaR·MDD·과잉매매와 기준선의 공정 비교, walk-forward/purge/embargo/final holdout 잠금. 충분한 독립 이벤트/거래 표본이 없으면 INSUFFICIENT_EVIDENCE/SHADOW. 기존 승인 전략 내 자동 선택 허용; 새 연구 모델의 자동 실제 주문 승격 금지. NORMAL→REDUCED→PAUSED→RETIRED와 계좌 HARD_LOCKOUT을 별도 상태기계로 구현.

**G. 종료 후 C+ 전체 재평가:** 청산 및 체결 대사 후 매크로·뉴스·7개 기술 프레임을 유효 snapshot으로 갱신, 새 독립 setup_id/signal_id로만 재진입. 같은 신호 반복 소진 및 빠른 재진입에 의한 whipsaw 위험 감시.

**H. 실행/관제:** FakeBroker 안전 드라이런, Python reference 의사결정, ProgramGarden 2.6.5 CodeNode/native parity, FastAPI/Next.js 관제(현재 상태·계좌 DD·전략 버전·주간 인정 거래·NO_TRADE 사유·이벤트 계획/공표·롤/데이터 provenance). 이중 실행 주체 금지, 주문 상태 UNKNOWN이나 브로커-원장 불일치 시 새 위험 증가 주문 불허.

## 테스트 및 수락 조건
상위 통합 설계 문서의 **T01~T15**(이벤트 이전/사후 as-of, NQ/MNQ 가격 매핑, 5분 1~3개 확인, CPI 급락 후 되돌림/포지션 유지, Hard Stop·TP 우선, 충돌·NO_TRADE, 주간 실제 체결 집계, 계약 수·증거금·잔여 위험, -6/-10 및 복구, PIT OOS/holdout, 전략 강등/미승인 승격 차단, partial fill/UNKNOWN/재시작/이중 실행, 사전 주문 잠금, 관제, CI·해시 재현)을 각각 테스트한다. 합성·mock·실데이터 테스트를 별도 표시한다. Next.js typecheck/build, Python tests, GitHub CI, 가능하면 Chromium 수행. 오류가 발견되면 수정 후 재실행. 핵심 기능이 미완이면 어떤 것은 구현됐고 왜 막혔는지 정확한 판정 제공.

## 주문 금지/권한
- **10월 18일까지** 대회 DEMO 주문/취소/정정/포지션 변경 요청 0건. 개발·read-only data·합성/FakeBroker·샌드박스 dry-run만.
- **10월 19일 이후** 대회 시작일만으로 자동 주문 개시 금지. 정식 대회 권한, 시세, 주문 및 보호 주문 기능, 증거금·계좌/포지션 대사, 단일 실행 주체 및 **사용자 별도 명시적 활성화 승인**이 모두 충족되어야 대회 DEMO 주문 가능.
- 실계좌/실자금 사용 절대 금지. 민감키·로컬 SQLite의 자동 Work 접근을 가정하지 말 것.
- Stage1의 연구 데이터 출하 판정은 BLOCKED, execution_permitted=false. 외부 확인 없이 PASS로 바꾸지 말 것.

## 납품/체크포인트
개발 브랜치에 실제 코드·테스트·버전 문서 커밋. 커밋 SHA, 실제 동작/테스트/CI/브라우저 결과, MOCK과 REAL의 구분, 미확정 외부 규정·실제 MNQ 장기/PIT 데이터·LS/PG 권한 차단, 다음 작업 우선순위를 보고할 것.
Work가 종료하기 전에 새 dated `CHAT_CONTINUITY_CHECKPOINT_YYYY-MM-DD.md` 또는 Work 결과 문서를 작성하고 `WORK_HANDOFF.md` 최상단 최신 포인터를 갱신해 다음 ChatGPT 대화에서 그대로 이어갈 수 있도록 할 것.
**본 파일은 지시문이 GitHub에 보관됐다는 증거일 뿐, Work가 실행됐거나 테스트가 통과했다는 의미가 아님.**
