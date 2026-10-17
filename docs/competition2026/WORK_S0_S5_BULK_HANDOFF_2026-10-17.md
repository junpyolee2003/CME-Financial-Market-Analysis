# Work 일괄 실행 인계 — 2026-10-17 / 10-18 ProgramGarden 사전 준비

## 사용자 확정 지시
오늘 S0 → S1 → S2 → S3 → S4 → S5 순서로 밑작업 이후 대규모 개발·실험·통합 검증을 Work로 일괄 실행. 10/18 ProgramGarden Windows 데스크톱 앱 이관을 위한 결과물을 제공한다. 중간 질의는 작업 순서를 바꾸지 않는다. 실제 미완료를 100%라고 표시하지 않는다.

## Work 시작 전 확인
- Repo `junpyolee2003/CME-Financial-Market-Analysis`; 브랜치 `axis-s0-s5-evidence-hardening-20261017`, Draft PR #4. 반드시 최신 HEAD fetch. 보호 원본 `competition-mnq-2026`, `beta-offline-20261017-programgarden-handoff` PR #3, 팀 `gold` 브랜치 손상 금지.
- 먼저 `docs/competition2026/WORK_HANDOFF.md`, `AXIS_S0_S5_FULL_COMPLETION_EXECUTION_ORDER_2026-10-17.md`, `S0_NQ_MACRO_ACCEPTANCE_AUDIT_2026-10-17.md`, `r1_sources.json`, `stage1_abc/stage1_decision.json` 및 CI를 읽어라.
- 10/17 현재 브랜치 마지막 커밋 `f888b03833cdf901935c9612270a21095c594f42` 는 작업 중 CI, 직전 `38df7adc01b59a167d7595bdccc3f9acdb9867c0` CI 4/4 통과. 시작 시 실상태 재확인.
- LS증권 해외선물 **모의** OPEN API 코드가 이미 존재하며 실제 MNQZ26 1분봉 31,809개(5m 6356,15m 2116), 18 이벤트 2 PIT 특성을 연구했다. `services/trading/ls_mnq_history.py` 의 read-only o3103 코드와 수집 archive, LS 추가 NQ 상품/TR 지원 여부를 **기존 등록 환경에서 먼저 확인**. '새 데이터 업체 필수'로 착각 금지. MNQ가 조회 가능하다는 것은 NQ가 조회 가능하다는 증명은 아니므로 NQ 응답 실제 확인. 사용자 명시적 승인 없는 계좌/주문/정정/취소/포지션/실계좌/모의계좌 인증·요청 금지. 저장소/환경에 비밀키 출력/복사/로그 금지. 접근 불가하면 안전한 코드/테스트 경로 완성 후 좁은 blocker 표시.
- 보유 31,809개는 WFO/holdout에 노출됐을 수 있으며 '독립 OOS'로 다시 이름 붙이지 않는다. 같은 LS 공급자에서 **미노출 시기** 또는 정책 사전 동결 이후 처음 도착한 봉을 사용하면 됨. 10/17 토요일에 아직 도착하지 않은 미래 봉을 만들 수 없음.

## 반드시 S0→S5 순차 실행
**S0 매크로·NQ**: repo의 실제 LS API 데이터·NQ 지원, CPI/FOMC/NFP/금리 및 macro collector 입력, NQ 거래소 세션·DST/roll, 1m/5m/10m/15m/60m·일/주 집계, 실측 최초 수신/발표/vintage/수정과 시점별 모델 provenance를 감사. 기존 `nq_import`, `nq_pipeline`, `reduced_macro`, `core_predict`, `w3/shadow` 변경분 재사용. 실패가 코드이면 묶어서 구현·회귀, 실제 데이터 권한/공식 명세 부재면 근거를 남긴 후 해당 서브게이트 BLOCKED.

**S1 MNQ/PIT**: 기존 LS 실물 분봉 DB/수집 경로 우선 사용. 조건부 Stage1 31,809개 원본 읽기 전용으로 연결하고 거래소 분봉 close-label, 유효 세션, 중복·수정 격리, 1m->상위 타임프레임 완성봉, roll/결측·PIT, 원장 증거. 실제 소스 경계와 백필 경계 표시.

**S2 ML**: 4개 모델×3 horizon, 기존 966 holdout과 R1 2325 WFO 노출 이력 불변. 실제 기존 데이터 내 TRAIN/DEVELOPMENT 분리로 재현 가능한 학습·기준선·누출/편향 테스트 및 모델 직렬화 동등성, 비용/불확실성/칼리브레이션; 새로운 독립 OOS로 둔갑 금지. 기존 모델 승인0 유지.

**S3 뉴스**: `gold` Team NewsItem 데이터 구조, 이미 추가된 `scripts/export_gold_news_to_bridge.py`, `scripts/audit_gold_news_bridge.py`, `services/trading/bplus/news_bridge/gold.py`, read-only SQL, 정정·중복·출처 시각·추출·뉴스 충격의 실증·회고 구분. 실제 Gold DB 접근 허가가 없다면 자격증명 없는 export 도구/QA까지만 완성. 기존 0실제뉴스를 1로 조작 금지.

**S4 전략/RiskGate**: W1/W2/W3 회귀 및 Short PnL 부호 정정 유지. TREND/BREAKOUT/PULLBACK/MEAN_REVERSION/EVENT/NO_TRADE의 signed costs 1/2/4x, portfolio walk-forward, E0 소프트 -6% 하드 -10%, stop-first/partial fill, C+다중 게이트, 복구·fencing·일관된 코드·CI. 실제 주문 전송과 실계좌 접속 금지.

**S5 독립 OOS**: `scripts/s5_preregister.py`, `quant/s5_evidence.py`의 사전등록·동결/first-receipt 안전 계약과 모델-전략-비용 해시를 완료. 이미 봤던 R1/holdout 재사용 금지. 같은 LS 모의 API의 **미래 신규 수신** 레코더와 노출 원장, 사전 예측 후 실제 결과가 성숙했을 때만 독립 평가. 도착하지 않은 자료·유의하지 않은 수익성을 완료로 선언하지 않는다.

## 빠른 실행 및 검증 방식
Stage마다 1) 미완료 원인 스냅샷, 2) **복수 관련 코드 수정을 한 묶음으로**, 3) 해당 영역 작은 pytest, 4) 연계 종료 시 전체 CI. 기존 CI polling 무한 반복 금지; 각 4/4 상태 사실만 기록. 한 스테이지가 독립 외부 입력 때문에 BLOCKED면 코드·테스트·인계 문서까지 완성하고 **증거 없이 완료 처리하지 않은 채** 순서상 다음으로 이동해 전체 납품 작업을 끝내라. 일부 차단이 전체 작업 진척을 멈추는 핑계가 되어선 안 됨.
- 모든 활동에 원본 데이터/커밋 해시, 시계/세션/월물/통화/PnL 단위, 입력 취급 범위, 새로운 실물자료 vs fixture 판별, 민감 정보 제외 로그 기록.
- 코드 변경은 보호 브랜치 직접 push/merge 없이 Draft 작업 브랜치/PR. `execution_permitted=false`, approved_models=0, approved_strategies=0, `G_INT3=BLOCKED`, no real/mock orders remain.
- 끝나면 `docs/competition2026/WORK_S0_S5_FINAL_ACCEPTANCE_2026-10-17.md`에 S0~S5 stage별 구현/실증/PIT/OOS/차단 상세, 실제 CI·커밋·산출물 경로, PG 이관 가능 범위, 미완료를 정확히 기록. 사용자는 결과·피드백만 확인한다. 추가 질문은 꼭 필요한 승인·접근에 한정.

## 납품 정의
오늘까지 **가능한 개발·통합·재현 검사** 최대한 수행하고 10/18 PG 이관 패키지 완성. 코드 100% vs 실증 100%를 명확히 분리; 진짜 새로운 독립 forward 데이터 없으면 S5 실증100% 불가. 권한 없는 API 호출/주문 실행 대신 차단 및 필요한 근거를 기록한다.
