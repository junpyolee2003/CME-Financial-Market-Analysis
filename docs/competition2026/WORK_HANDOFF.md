# WORK HANDOFF — 2026 CME MNQ autonomous competition agent

Last prepared: 2026-10-15 (KST). Source of truth: GitHub private repository
`junpyolee2003/CME-Financial-Market-Analysis`,
development branch `competition-mnq-2026`. Preserve the original
`NASDAQ100` branch and all frozen research artifacts.

## Latest Work checkpoint

Read `IMPLEMENTATION_REPORT.md` and `CLOUD_RUNBOOK.md` after this file. The complete user instruction plus highest-priority pre-opening embargo is preserved in `USER_MISSION_2026-10-15.md`. Fake execution, data contracts, offline candidate research, /trading and native ProgramGarden dry-run are implemented. Actual MNQ data/OOS, production broker order adapter and hosted contest import remain blockers; do not infer complete readiness.

## MISSION AND NON-NEGOTIABLE USER INTENT

Build an **operationally autonomous**, exclusively **LS Securities competition DEMO**
MNQ futures trading system: read data → analyze macro/event/market state →
select from tested strategies (or abstain) → generate entry/exit →
independently enforce risk rules → route permitted *demo* orders →
reconcile fills/positions → track P&L/MDD → recover after faults →
explain all decisions in the existing dashboard and make the decision
contract portable to ProgramGarden's competition chatbot/workflow.

After **one explicit user-approved enablement** for the correctly verified competition
DEMO account, orders do **not** require individual user approval. Ongoing
automatic operation is the target, but risk-stop, account mismatch, data staleness,
unknown order state, major data defects or rule violations trigger **no new orders**.
No program may place real-money trades or silently fallback to real API.
A return-maximization target is NOT a promise of profitability. The system must
permit FLAT / NO_TRADE whenever expected net edge cannot be justified.

Separate:
- **Development autonomy (Work):** inspect/code/run tests/fix/retest/document
  without requesting intermediate screenshots; commit to competition branch.
- **Trading autonomy (runtime):** deterministic, auditable per-event control using
  pre-validated strategies and inputs; no manual review per trade once enabled.
- **Learning autonomy (research):** AI can propose new factors, parameters,
  candidate strategies and train/test them continuously, but new **live-executed**
  versions need fixed research gates, reproducible evaluations, and release approval.
  No unsupervised self-editing of order-routing or risk limits during the contest.

## EXACT REPOSITORY BASELINE (inspect first; don't assume tests passed in cloud)

Current source layout:
- Research macro: `src/regime/*`, `services/runtime/regime.py`
- Part 6 model artifacts: `src/part6b/*`, `src/part6c/*`, frozen
  `analysis/modeling/part6*`
- Part 7 research/strategies: `src/part7/{signals,risk,event_gate,portfolio}.py`;
  current tactical horizons are **5D/10D**, NOT 5-minute predictions
- Operational macro/context: `services/integration/live_analysis.py`
- Actual CME **delayed** history (Massive) vs **non-CME** Binance QQQUSDT proxy:
  `services/runtime/market_data.py`
- LS DEMO read-only diagnostic probes: `services/trading/ls_*.py`
- Existing V1 5-minute breakout + 15-minute EMA20/60 + ATR:
  `services/trading/core.py`
- Basic next-bar-open single-contract backtest (limited MDD model):
  `services/trading/backtest.py`
- SQLite order-intent idempotency (not a broker or fill adapter):
  `services/trading/ledger.py`
- FastAPI: `services/api/app.py`
- Next.js terminal: `terminal/{app,components,lib}`
- Tests: `tests/trading`; user locally confirmed 41 passed on 2026-10-15
  BEFORE latest code change; confirm the current branch's tests yourself.
- The MNQ Actions workflow `.github/workflows/mnq-competition.yml`
  was missing `websockets` and schema validation dependencies; a CI patch is
  now committed in the handoff branch. **Verify it actually passes** before claiming green.

## CONFIRMED BROKER FINDINGS (2026-10-15)

With **DEMO ONLY** credentials in ignored local `.env`:
- OAuth succeeded.
- `o3101` enumerated 599 overseas-futures master records including MNQZ26.
- `o3105` returned actual MNQZ26 last-trade snapshot; NOT real-time proof.
- `o3103` returned 180 MNQZ26 1-minute bars (limited sample; historical freshness unknown).
- DEMO port 29443: TCP, TLS and HTTP WebSocket Upgrade (101) all succeeded
  using path `/websocket`. OVC subscription received one non-trade frame then
  remote normal close. Latest parser logs safe broker subscription codes,
  but no user-run result on that version.
- DEMO account queries `CIDBQ03000` / `CIDBQ01500` rejected with
  codes 00136 and 00707 even after including required fields. Account not verified.
- Tournament FAQ screenshot says CME paid-data entitlements will be provisioned
  AFTER start and sent by SMS; do not assume pre-start OVC rejection is permanent.
- Dedicated **competition** entitlement might differ from the general
  ProgramGarden HKEX-only paper-trading documentation.

DO NOT request API keys/screenshots of `.env`. Work cloud needs its own
user-approved secrets injection, and tests without keys must run via mocked
provider/paper broker; cloud credentials MUST NOT be copied into code or logs.

## TARGET RUNTIME: ONE STRATEGY CORE, TWO ADAPTERS

High-level pipeline:
`
[MACRO/event PIT + true MNQ contract market feed]
    → [Data provenance + completeness + freshness & CME hours]
    → [Regime features + intraday technical features]
    → [Strategy selector: validated trend/breakout/mean-revert / FLAT]
    → [Candidate decision: side, confidence, stops, reason, risk]
    → [Independent hard RiskGate (immutable upper bounds)]
    → [Order coordinator & durable idempotency]
    → [Executor: FakeBroker | LS_CompetitionDemo | ProgramGardenBridge]
    → [Broker authoritative position/order reconciliation]
    → [Events/status/equity/MDD/dashboard]
`

Strategy core must be deterministic on a versioned snapshot even if an LLM
generates a narrative or candidate hypothesis. LLM does NOT generate an
arbitrary authenticated order or change the risk gate.

Port all decisions via `docs/competition2026/decision.schema.json` and adapt
ProgramGarden nodes to it. ProgramGarden engine is a **deployment adapter**,
not a place to recreate divergent trading logic. When source import is
impossible, implement a tested parity-equivalent native workflow and compare
its emitted decisions against the Python reference; never claim code
was transferred verbatim without testing.

**Single-authority trading**: at any moment EXACTLY ONE executor instance is
permitted to submit competition orders. The standalone bot and a ProgramGarden
workflow must never both be enabled against the same account. Use fencing
tokens/lease + broker confirmation and explicitly disable the other path
before switching environments.

## STRATEGY RESEARCH REQUIREMENTS

1. **Baseline**: use the existing completed-5m breakout, completed-15m
   EMA20/EMA60 directional filter, ATR14 protective-stop candidate.
2. **Candidates**: trend-following, mean-reversion and volatility-breakout
   regimes. Every extra model must beat the simpler baseline after estimated
   fees/slippage OOS; otherwise exclude it. No unbacked AI "confidence."
3. **Macro**: rate curve, inflation/growth, DXY, VIX/VXN, NDX/market breadth,
   cross-assets and high-impact CPI/FOMC/NFP. Use as **lagged
   risk/position-size/entry gates**, not as invented predictive 5m labels.
   Record observation time + publication time + availability as-of-time.
4. **Frozen Part 6/7** are reference research; never modify/retrain them in
   place. Apply explicit provenance and horizon compatibility.
5. **Candidate learning**: run automatic research offline with regime-stratified
   walk-forward, feature ablations, multiple-trial correction/parameter
   sensitivity and conservative costs. Keep challenger versions in shadow.
   Promote to the active DEMO run only after quantified improvement,
   reproducibility checks and explicit enablement of a reviewed release.
6. **Risk**: initially one MNQ contract max and no adding to losers;
   compute per-trade risk, daily real+unrealized PnL limits, max margin
   affordability, independent protective orders, stale-data stop,
   no duplicate in-flight orders; conservative slippage/gap assumptions.
   Existing 0.25%-per-trade and 1%-per-day values are TEST DEFAULTS,
   not verified contest-approved optimal settings. Never raise risk
   automatically to force the contest's minimum transaction count.
7. **Performance**: event-time equity and MDD including unrealized
   exposure; after-cost return, drawdown, PF, OOS consistency, weekly
   qualifying transactions per latest contest rules. Unknown broker/exchange
   calendar or missing release timestamps → NO_TRADE.

## WORK EXECUTION PHASES (RUN WITHOUT PER-STEP USER INTERRUPTION)

P0. Gate check and reproducible CI (high priority):
    - Check organizer rules on standalone Python, ProgramGarden and cloud
      eligibility; capture sources and mark unknowns.
    - Verify CI Python dependency patch, add Next.js typecheck/test/build and repair any failing tests.
    - Audit existing paths, freeze baseline, ensure no secret files tracked.
P1. Contracts + data:
    - Typed decision schema with provenance, observation/release timestamps,
      economic release calendar, contract, actual/delayed/proxy role.
    - Archive paginated actual MNQ bars for backtest (1m/5m), gaps/duplicates,
      CME session boundaries and contract roll; safe cloud test fixtures.
P2. Research engine:
    - Implement baseline + shortlisted alternatives; walk-forward OOS and
      ablations; report rejection/selection criteria, uncertainty, costs.
P3. Runtime DEMO/PAPER:
    - FakeBroker state machine and deterministic simulator first.
    - LS Competition Demo broker adapter behind locked feature flag;
      API response, working orders, fills, cancel, partial fills, timeout
      reconciliation. Do not issue actual orders before permission+consent.
    - One execution owner, persistence, recovery, circuit breakers,
      pre-entry protective order capability and post-fill protective stop presence,
      with emergency flatten policy and broker error contingency.
P4. Dashboard:
    - Add /trading view and FastAPI read-only status/strategy/signal/orders/
      equity/risk/provenance/log endpoints; secure state-changing admin
      controls with authentication; explain NO_TRADE with reason.
    - Never poll broker from the browser or expose secrets.
P5. ProgramGarden PORT:
    - Inspect exact installed platform/library schema and full official
      documentation, compile portable workflow/dynamic plugin/CodeNode
      mapping, run WorkflowExecutor.validate and dry_run.
    - Compare Python decisions vs ProgramGarden decisions on fixed fixtures.
    - Target ProgramGarden competition chatbot as a second consumer:
      write exact context prompt, graph spec and safe JSON artifacts.
P6. Deploy/verify:
    - Docker/Compose or supported equivalent with persistent data/secret
      injection, monitored daemon, lease lock, restart safe, operational
      runbook, time sync, broker maintenance/outage behavior.
    - Simulated chaos test: disconnect, stale ticks, missed macro updates,
      duplicate signals, order unknown, partial fill, gap/roll, kill-switch,
      second process, rejected protective stop, quota, clock skew.
    - Run full tests and report terminal outcomes, measured coverage,
      exact Git SHA, truthful remaining blockers.

## NONNEGOTIABLE ACCEPTANCE GATES

A. Unit/integration CI green and test logs linked, no real-key dependencies.
B. Deterministic replay parity, no look-ahead, ≥ realistic OOS spanning
   different market environments; if insufficient history, explicitly
   "NOT VALIDATED" and never invent profitable results.
C. Human-reviewed entry enablement for a specified COMPETITION DEMO account
   ONLY; autonomous subsequent demo orders, but no real account code path.
D. Account, positions, outstanding orders and execution feed verifiably
   reconciled with LS DEMO; if tournament entitlement unavailable, status
   `BLOCKED_EXTERNAL_ENTITLEMENT`, not "ready."
E. Broker-side stop protection verified, all unknown orders fail-closed;
   no blind resend. State survives restart.
F. Exactly one executor controls demo orders; dual-run prevention is tested.
G. ProgramGarden workflow validates/dry-runs with documented version;
   if official competitor platform forbids custom Python/cloud or lacks
   CME DEMO entitlement, deliver clear blocker and alternate approved
   native ProgramGarden method rather than circumvent.
H. Winner claims forbidden: show OOS return/MDD with assumptions and
   missing validation, do not optimize exclusively for historical profit.

## RESPONSE FORMAT AT WORK COMPLETION

Deliver: GitHub commit/PR links; architecture + state diagram; test CI outcomes;
MNQ dataset coverage and provenance; risk/strategy decisions; WFV report;
ProgramGarden **validated** importable workflow or precise unsupported
features with reproducible error; deployment and emergency shutdown guide;
tournament-day entitlement steps and outstanding blockers. Include a quick
start with commands but do not ask the user to manually run every test.

Use branch `competition-mnq-2026` or isolated subbranches
targeting it, never modify `NASDAQ100`. Do not merge without review.

## HARD PHASE BOUNDARY — NO BROKER ORDERS BEFORE COMPETITION START

The user explicitly clarified the pre-competition scope on 2026-10-15.

**Through 2026-10-18 (KST), development and verification ONLY.** Work may autonomously build models, research strategies, collect read-only market data, backtest, run walk-forward validation, run local FakeBroker / paper simulations, generate ProgramGarden workflows, test dry-run/parity, construct dashboards and deployment scaffolding. **Do NOT transmit any order, cancellation, or position-changing request to the LS Securities competition DEMO API or the ProgramGarden tournament account before the contest opens.** This includes supposedly harmless test orders. No real-account endpoints at any time.

**On or after 2026-10-19 (KST), the date alone does NOT authorize placing demo orders.** First verify official contest opening and eligibility, entitled real-time MNQ CME feed, activated competition demo account, permissible execution route, order/position reconciliation and broker-side protections. Report verification results and obtain separate, explicit user authorization to arm the competition DEMO execution system. Until then, remain in read-only / dry-run / shadow mode and keep execution-disabled gates closed.

Work's deliverable **before the tournament** is a thoroughly tested, operationally ready MODEL/STRATEGY/SYSTEM PACKAGE awaiting activation; it is NOT an early live paper-trading operation. The system should eventually manage trades autonomously after verification and the user's explicit activation, without per-trade approvals, subject to hard risk gates. Preserve this distinction in the dashboard, documentation and ProgramGarden chatbot prompt.

