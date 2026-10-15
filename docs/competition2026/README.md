# 2026 CME MNQ Competition — Work → ProgramGarden Handoff

Prepared 2026-10-15 KST. Owner repo:
https://github.com/junpyolee2003/CME-Financial-Market-Analysis
Branch: `competition-mnq-2026` (keep `NASDAQ100` unchanged).

## Work implementation update (2026-10-15)

See [IMPLEMENTATION_REPORT.md](IMPLEMENTATION_REPORT.md), [CLOUD_RUNBOOK.md](CLOUD_RUNBOOK.md), and the verbatim [USER_MISSION_2026-10-15.md](USER_MISSION_2026-10-15.md). Offline FakeBroker, marked-equity backtest, seven-candidate research, `/trading`, and native ProgramGarden baseline/selector-risk dry-run are now implemented. **Actual MNQ profitability, competition app integration, broker order transport and deployment are still NOT validated. No order was sent.**

## Strategic goal

An **autonomous, research-driven and risk-controlled** MNQ strategy
that needs no human per-trade approval AFTER the user opts into
the special, verified competition-DEMO execution account once.
System automatically selects from approved models or NO_TRADE,
monitors economic data/contract quotes, submits/cancels/recovers demo
orders, protects downside and reports its own process.
Profitability is a RESEARCH HYPOTHESIS, not an assured feature.

Maintain the existing macro dashboard/Part 6/7 research and add a
fully separate broker execution plane with hard limits. Export exact
inputs/decisions, not a fictional claim that a private GitHub source
tree can be pasted wholesale into ProgramGarden's AI chat.

## Read these files IN ORDER

1. [WORK_HANDOFF.md](WORK_HANDOFF.md): **Full Work mission**, phases,
   repo code-map, safe autonomy, completion criteria.
2. [PROGRAMGARDEN_PORT.md](PROGRAMGARDEN_PORT.md): three migration routes,
   platform caveats, broker permissions and parity validation.
3. [decision.schema.json](decision.schema.json): **portable typed**
   strategy output contract. NOT an order route or an authorization.
4. [PG_CHAT_PROMPT.md](PG_CHAT_PROMPT.md): ready-to-paste Korean contest
   ProgramGarden chatbot request after Work produces validated artifacts.
5. [decision.example.NO_TRADE.json](decision.example.NO_TRADE.json):
   secret-free, non-executable exchange fixture for transfer and safety parity.

## Readiness snapshot / DO NOT MISREPRESENT

| Gate | Status 2026-10-15 | Evidence |
|---|---|---|
| MNQ contract master | VERIFIED | LS DEMO o3101 returned 599, MNQZ26 present |
| MNQ snapshot | VERIFIED_SNAPSHOT | LS DEMO o3105 trade price, real-time not proven |
| MNQ 1m history | VERIFIED_LIMITED | o3103 returned 180 bars |
| WebSocket TCP/TLS/HTTP upgrade | VERIFIED | DEMO port 29443 path /websocket HTTP 101 |
| OVC real-time trade subscription | BLOCKED_EXTERNAL_OR_SUBSCRIPTION | One non-trade frame, then peer-close |
| Demo cash and holdings | NOT_VERIFIED | CIDBQ03000 error 00136, CIDBQ01500 error 00707 |
| Broker order placement | NOT_ATTEMPTED | No simulated or live orders sent |
| Cloud Python test pipeline | EXPANDED_CI_LINKED | initial expanded run: terminal 49 + backend 206 + PG 9 passed; isolated dependency fix follows; latest Actions is authoritative |
| ProgramGarden contest import | NOT_ATTEMPTED | No project/contest app access yet |
| Strategy profitability | NOT_VALIDATED | Offline synthetic 5m fixtures only |
| Runtime daemon + UI + order reconcile | FAKE_IMPLEMENTED | fake state/recovery, read-only telemetry and /trading; broker adapter remains locked |

Historical user-confirmed test count: 41 trading tests on 2026-10-15
BEFORE last read-only WebSocket response-parser change. This is a
**local** test result; Work must run all CI and integration tests itself.
No claim of unattended readiness.

## Critical portability caveat

Public ProgramGarden open-source docs state HKEX-only futures paper
simulation, explicitly excluding CME; a special tournament exception
is independently announced and FAQ screenshots indicate CME MNQ demo
+ paid data entitlement after contest start. Do not conflate these.
The exact competition account and ProgramGarden execution permission
must be confirmed in the official tournament environment. No
unapproved real-account workaround.

## Contest / scheduling

- Instrument: CME Micro E-mini Nasdaq-100, currently listed MNQZ26,
  verify correct listed expiry and trading session.
- Contest: 2026-10-19 → 2026-11-13, four weeks.
- Press says $1 per contract per side; backtest must verify rate.
- Ranking combines returns and max drawdown (verify exact formula).
- Weekly minimum transaction counting ambiguous across press and FAQ;
  obtain exact official definition in writing.
- Expected special CME paid feed provisioning after start per event FAQ
  screenshot. Do not treat unsupported earlier demo OVC as surprise.

## Work task entry point — copy the following into Work mode

Read the private GitHub repo
`junpyolee2003/CME-Financial-Market-Analysis`, branch
`competition-mnq-2026`, and execute the complete scoped work
in `docs/competition2026/WORK_HANDOFF.md`.
Use `PROGRAMGARDEN_PORT.md` and `decision.schema.json`
to make the strategy architecture **portable into the official
competition ProgramGarden AI chatbot/workflow**, not just a separate
Python trading script. Build tested research/backtest + standalone
paper strategy engine + ProgramGarden native bridge/import candidate +
existing FastAPI/Next.js trading monitor. Make code changes, run actual
cloud Python/JS tests, inspect failures, fix and repeat until feasible.
Autonomous runtime trading is allowed **only inside an explicitly armed
and independently verified DEMO competition account** with independent
hard risk gates. Never route live-money orders or request the user's
secrets via chat. Do not merge into NASDAQ100. Report actual tests,
OOS performance, ProgramGarden compatibility, remaining event-day
broker/paid-feed blockers and links to commits/PRs. Ask me only for
necessary organizer entitlements or the final one-time DEMO enablement;
do not ask me to manually run your development tests.

## Reference URLs

- https://docs.programgarden.com/docs/library
- https://docs.programgarden.com/docs/library/nodes/ai-agent-guide
- https://docs.programgarden.com/docs/library/nodes/node-runner-guide
- https://github.com/programgarden/programgarden
- https://docs.programgarden.com/docs/dashboard/ai-assistant/chat-with-ai
- https://programgarden.com/faq
- https://www.etnews.com/20260923000108

## Next autonomous tasks for Work

- Run/fix GitHub Actions CI after dependency patch and assert unit safety redaction.
- Validate `decision.schema.json` against both FLAT and positive
  examples; ensure no executable authorization can be inferred from
  malformed or stale input.
- Do feature-time provenance audit of Part 6/7 and operational macro.
- Create multi-regime OOS research report and cost-sensitive comparisons.
- Build and test sole-owner simulation execution, risk, reconciliation.
- Generate and validate **native ProgramGarden** JSON or documented
  compatible alternate after inspecting installed version/node schemas.
- Build the dashboard trading monitor; print non-approval blockers.
- Finalize runbook, test results, exact commit and unattended
  deployment limitations.

## Dated priority / deliverables (target, NOT promised)

- **Oct 15**: CI/contract validation; broker/demo permission audit; source
  provenance; data quality and ProgramGarden node version audit.
- **Oct 16**: historical MNQ data retention, baseline and macro-vs-no-macro
  walk-forward study; reject unprofitable candidates.
- **Oct 17**: paper execution engine, reconciled order state, protective exits,
  recovery/kill-switch, single-writer lock.
- **Oct 18**: native ProgramGarden workflow/dry-run/parity plus /trading
  monitor and deployment/incident runbook; if import impossible, produce
  validated compatible route and precise blocker.
- **Oct 19+**: after organizer enables CME data and DEMO, test account and
  broker-side protection with explicit activation consent. If gates fail,
  remain NO_TRADE instead of silently falling back to live orders.

Performance objective: maximize **realistic, after-cost, out-of-sample
return under drawdown / execution constraints**, NOT tune a historical
curve until it looks profitable. No guaranteed return.

## Competition opening is a hard order embargo

**Before 2026-10-19 KST: models, backtests, FakeBroker simulation, and ProgramGarden dry-run ONLY.** No LS Securities competition DEMO order/cancel/change operations, no ProgramGarden competition order execution, and never any live-account order. No one may assume a demo account is safe for pre-contest test orders.

**2026-10-19 or later:** competition opening does not itself switch orders on. Inspect CME entitlement, account/position/order reconciliation, organizer rules, and native ProgramGarden or external runtime capability; obtain the user's *separate express authorization* before arming the verified competition demo. Work must finish implementation and dry-run testing ahead of time, not execute a trade as part of its development task.


## 1축 재감사 — 팀 전체 CME 대시보드와 원본 연구 (2026-10-15)

- [AXIS1_FULL_TEAM_SOURCE_AUDIT_2026-10-15.md](AXIS1_FULL_TEAM_SOURCE_AUDIT_2026-10-15.md): **8개 브랜치의 팀 데이터셋, 분석 모델, 3종 대시보드, 실제 미반영 원본, NQ 연계 우선순위** 종합 감사. 최종 CME 대시보드에 Gold/Silver/WTI/NG 원본 표와 뉴스 수집 코드가 아직 없다는 사실 포함.
- [AXIS1_TEAM_SOURCE_INTEGRATION_MATRIX.csv](AXIS1_TEAM_SOURCE_INTEGRATION_MATRIX.csv): **19개 구성요소의 원본·최신 포함 상태·역할·포팅 우선순위** 기계 판독 표.
- [AXIS1_DASHBOARD_DATA_FRAMEWORK_AUDIT_2026-10-15.md](AXIS1_DASHBOARD_DATA_FRAMEWORK_AUDIT_2026-10-15.md): 최초 데이터 출처/PIT/분석 프레임워크 감사.

1축 후속 개발자는 **새로운 코딩 전에 두 번째 (종합) 감사를 반드시 먼저 읽을 것.** 과거 Part 5A의 REUSE/COMPACT_EVIDENCE_ADAPTER 표기만으로 팀 연구 원본이 시스템에 합쳐졌다고 가정하지 말 것. 뉴스 시스템은 Gold(2채널)와 Silver(5채널) 두 개이며 silver 브랜치는 Part5A 기준 이후 추가 커밋이 있음. 현재 문서는 읽기 전용 감사이며 기능을 통합한 것 자체는 아니다.

- [AXIS1_AUTOMATIC_INGESTION_MODEL_EXECUTION_AUDIT_2026-10-15.md](AXIS1_AUTOMATIC_INGESTION_MODEL_EXECUTION_AUDIT_2026-10-15.md): 11개 스케줄러 작업의 실제 시작 코드, 매크로 운영 레짐 실행 vs Part6 동결 조회 차이, CME 실시간 시세 부재, Gold/Silver 뉴스 미통합, 상태 API의 false-green 리스크, 읽기 전용 실서비스 검증 절차. **자동화 구현=24시간 실제 구동 아님**.

- [AXIS1_LIVE_SCREENSHOT_TRIAGE_2026-10-15.md](AXIS1_LIVE_SCREENSHOT_TRIAGE_2026-10-15.md): 실제 사용자의 데이터 상태 화면(10월15일 KST)에서 확인된 공급자별 수집 성공, 매크로 레짐 DEGRADED, 일정보완 항목, 수정된 false-green/stale 모델 코드, 최신 CI와 후속 읽기 전용 진단.

- [AXIS1_P0_REGIME_AUTOMATION_REPAIR_2026-10-15.md](AXIS1_P0_REGIME_AUTOMATION_REPAIR_2026-10-15.md): 실제 대시보드 실행 기록을 근거로 매크로 레짐 실패를 추적하고, 안전한 원천/빈티지/ISM 진단 API+UI, 부분 성공 레짐 보존, stale/false-green 차단 및 테스트를 정리한 1축 P0 인수 문서.

- [AXIS1_REDUCED_MACRO_FALLBACK_V1_2026-10-15.md](AXIS1_REDUCED_MACRO_FALLBACK_V1_2026-10-15.md): **MOVE/ISM 등 일부 소스가 불능이어도 공식 FRED 지표로 계속 분석**하는 새 축소형 매크로 운영 엔진. 정규 31-input 검증 레짐 우선, 부분 결측 커버리지·CPI/PCE YoY 상승률 변화, 자동 FRED 수집/재산출, 별도 API/UI, 표본외 미검증 및 매매 금지 경계 명시.

## 1축 운영 분석 및 원본 증거 통합 (2026-10-15)

- `services/axis1/`: 현재 설명 분석, 공개 뉴스 수신 정규화, 버전 고정 원본 증거, 별도 NQ 후보 검증.
- `GET /api/v1/axis1/nq`, `/axis1/news`, `/axis1/evidence?asset=NQ`: 읽기 전용. 주문 활성화 경로 없음.
- `research_sources/manifest.json`: 원본 브랜치 커밋과 Git blob SHA로 고정. 원본 연구 코드는 실행하거나 현재 모델로 승격하지 않음.
- `analysis/operational/nq_v1/validation.json`: ALFRED 최초 발표 + Yahoo 보조 가격의 워크포워드/홀드아웃. 새 후보 미채택, 수익성 검증 아님.
- 공개 뉴스 자동 수집은 `ENABLE_PUBLIC_NEWS_INGESTION=true`에서만 수신. 기본 미연결이며 Telegram 세션·알림 발송기 미사용.
- Chromium 통합 검증: `cd terminal && npx playwright install --with-deps chromium && npx playwright test`.
- 운영 분석은 개별 수집 및 스케줄러 완료 후 재계산. API도 현재 입력을 다시 검사하므로 저장 결과의 오래된 정상 상태를 재사용하지 않음.

현재 FRED API 키가 없으면 공식 공개 graph CSV 현재값 경로를 사용합니다. 발표 시각과 과거 빈티지는 제공되지 않으므로 축소형 설명 분석에만 사용하며 정규 31개 입력/PIT 검증을 통과한 것으로 승격하지 않습니다. 축소형 모델 계열은 `reduced_macro_descriptive_v1`, 이번 시점·기간 신선도 수정은 revision `1.1.0`입니다.
CFTC 현재 수집은 NQ의 TFF leveraged funds와 원자재의 Disaggregated managed money를 구분합니다. Legacy 비상업 포지션을 managed money로 표기하지 않습니다.

최종 구현·실수집·검증·미해결 의존성: [AXIS1_IMPLEMENTATION_FINAL_2026-10-15.md](AXIS1_IMPLEMENTATION_FINAL_2026-10-15.md). 근거 JSON은 `analysis/operational/nq_v1/`에 저장했다.


## Axis 2 Stage 1 A·B·C — 2026-10-15

실제 MNQ 31,809행에 공식 CPI PIT 특징 2개를 결합했습니다. 5분 6,356행·15분 2,116행, 소스·시리즈 판정 101항목, 실제 출력 2회 해시 재현 완료. LS 시간 정의·특별 세션·무거래/롤오버 한계로 최종 Stage 1은 **BLOCKED**이며 연구·주문 승인은 없습니다. 실데이터는 별도 제공하며 Git에는 코드·검증 메타데이터만 반영합니다.

[최종 판정서](AXIS2_STAGE1_ABC_FINAL_2026-10-15.md) · [재현 실행기](AXIS2_STAGE1_RUNNER.md)
