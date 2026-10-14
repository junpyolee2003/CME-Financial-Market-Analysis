# ProgramGarden Competition Portability & AI Chatbot Handoff

Status (2026-10-15): **ProgramGarden 2.6.5 offline native schema validation and 9 baseline/selector-risk CodeNode dry-runs passed. NOT imported or tested inside the competition ProgramGarden account.** See `programgarden/{workflow.json,code_node.py,samples.jsonl,parity_report.json}`, `scripts/validate_mnq_programgarden.py`, and `CLOUD_RUNBOOK.md`. No broker or order node exists in this workflow.

## Official sources to inspect

- App and FAQ: https://programgarden.com/faq
- Library/limitations: https://docs.programgarden.com/docs/library
- AI agents, node/edge structured output:
  https://docs.programgarden.com/docs/library/nodes/ai-agent-guide
- NodeRunner foreign futures account/market/order nodes:
  https://docs.programgarden.com/docs/library/nodes/node-runner-guide
- Workflow chatbot: https://docs.programgarden.com/docs/dashboard/ai-assistant/chat-with-ai
- Open-source implementation and workflow DSL context:
  https://github.com/programgarden/programgarden
- Tournament (Sep 23, 2026 coverage):
  https://www.etnews.com/20260923000108

**CRITICAL INCONSISTENCY**: General public open-source docs indicate
HKEX-only paper futures and no CME simulated trading. Contest
announcements/FAQ screenshots indicate specially entitled **CME MNQ
simulation** and paid CME quote access provisioned after 2026-10-19.
Never presume the standard simulator supports the contest. Confirm
the exact tournament-specific broker account binding, CME market-data
entitlement, cloud host, permitted custom code/plugin/API, and whether
the contest's performance attribution requires ProgramGarden-originated
orders. A generic ProgramGarden "simulation" toggle is NOT proof that
competition MNQ demo orders are supported.

**SOURCE-OF-TRUTH / PRIMARY STRATEGY IMPLEMENTATION**:
`services/trading/*`, with executable decisions serialized to
`docs/competition2026/decision.schema.json`.
Never translate frozen 5D/10D Part7 forecasts into minute-by-minute order
signals; use them only as higher-horizon risk context after PIT checks.

## Portability routes (preferred order)

### Route A — official ProgramGarden-native workflow (preferred for contest)

1. On the actual contest app, record ProgramGarden platform/library
   version, available account type, overseas futures node types,
   CodeNode/plugin support and workflow import/export facility.
2. Create a *native* node graph by the ProgramGarden AI chatbot or
   officially documented workflow JSON import. CLI alone is not evidence
   the hosted app can import arbitrary JSON.
3. Recreate or call strategy core's pure functions via:
   - **CodeNode sandbox Python** *only if* the hosted editor supports
     CodeNode and the node input/module/time/memory limits permit it;
   - a community/dynamic strategy plugin if user deployment is allowed;
   - else a tested equivalent DAG of native indicator/condition nodes.
4. Use native LS **OverseasFutures** data/broker/account/real-time/order
   nodes only after contest-specific CME DEMO mappings are verified.
5. Wire a deterministic **RiskGate** before any order node.
   Broker-side position/order truth overrides strategy assumptions.
   A pre-entry risk gate verifies that protective-exit *capability* exists;
   after fill, reconcile actual broker-attached protective order placement.
6. Validate via `WorkflowExecutor.validate()` and execute a
   dry-run with `context_params={"dry_run": True, "max_cycles": 1}`.
   Verify the exact installed library version; never invent node fields.
7. Run **decision parity tests** on the same history/event/provenance
   fixtures; fail if sides, quantities, stop/target, or reject reasons
   differ. Run native execution solely on FAKE / competition DEMO.
8. Enable only a single executor, never both native PG and standalone
   Python order writers simultaneously.

Candidate native graph (concept; must derive exact JSON field schemas):

`
Schedule/CompletedBar/MNQMarketData
      + PITMacroAndEventStatus (read-only, portable snapshot)
             ↓
      DataIntegrity + EntitlementCheck
             ↓
      Regime/StrategySelector (CodeNode or native indicators)
             ↓
      DecisionSchemaValidator
             ↓
      BrokerPosition/WorkingOrder Snapshot
             ↓
      Separate Hard RiskGate (refuses unknown data)
          ├─ REJECT → journal + user alert
          └─ APPROVE → Competition DEMO order node
                        ↓
                   order/fill reconciliation
                        ↓
                 protective stop/target verification
                        ↓
                 journal + monitoring
`

If a ProgramGarden AIAgentNode is used: its **structured** output
may explain regime/context or *suggest* candidate strategy, but
it must not bypass hard numerical risk gates, independently set broker
order size, or modify production executable strategy code.
The documented real-time feed → AIAgent connection requires a
ThrottleNode. Never call the LLM every tick.

### Route B — outside Python research + ProgramGarden execution bridge

Work builds and runs research/backtest in the private repository;
the online dashboard or an explicitly authorized webhook can expose
a **signed, read-only, versioned strategy decision snapshot**.
ProgramGarden obtains it via an approved HTTPRequestNode if its sandbox
and contest rules allow external outbound access. The ProgramGarden
broker is the **sole order executor**. Signatures, TTL, replay
protection, stable strategy revision and fail-closed behavior mandatory.
Never post keys to an outside service or to chatbot prompts.

This route depends on the app's network allowlist, host reachability,
contest policy, and cloud/desktop environment. Test before relying on it.

### Route C — independent external Python DEMO execution

Use only if organizers explicitly permit externally hosted LS DEMO
order execution and results count toward competition standings.
The dashboard remains the independent observing interface.
ProgramGarden chatbot then receives code summaries, test outcomes
and an equivalent non-executing workflow for analysis/display.
Do NOT run competing ProgramGarden order nodes alongside the Python bot.

## Migration artifact requirements

Under `docs/competition2026/`:
- `WORK_HANDOFF.md`: full instructions for autonomous cloud developer.
- `PROGRAMGARDEN_PORT.md`: this bridge specification.
- `decision.schema.json`: typed JSON boundary for recommendations,
  risk blockers, positioning, timestamps and provenance.
- `PG_CHAT_PROMPT.md`: copy-paste prompt for contest chatbot.
- `README.md`: readiness dashboard/implementation status.

Generated by Work at runtime:
- `programgarden/workflow.json` (ONLY if validated against installed schema),
  `programgarden/code_node.py` or plugin if permitted,
  `programgarden/samples.jsonl` (synthetic, no account secrets),
  `programgarden/parity_report.json` with compare outputs,
  validation/export/import instructions and version pins.
- When importing externally compiled strategy into PG is impossible:
  a native reproduction with parity tests, not a false "verbatim transfer."
- If a sandbox disallows private source imports or HTTP requests,
  create a self-contained permissible function with identical tests.
  Do not try to bypass sandbox/network limits.

## Portable signal contract and behavior

Input: contract, 1m/5m completed bars, broker timestamp, source role,
PIT macro regime and risk events, current broker account/positions/order
state, strategy revision, risk policy revision, engine run id.

Output: `FLAT/LONG/SHORT` + confidence calibration (optional),
risk/rejection rationale, protective stop/target, no-trade reason,
position constraint, strategy version, evidence timestamps and
`execution_permitted` default **false**.

Important: the same serialized decision can be used for comparison but
MUST NEVER be treated as an executable instruction until the receiving
platform confirms correct account, contract/price, risk, freshness and
orders. A copied AI chatbot explanation is not an execution program.

## Contest rule checklist requiring human/organizer confirmation

1. Does the competition accept orders placed directly via standalone
   LS Securities Python OpenAPI vs only ProgramGarden-produced workflows?
2. Is **CME MNQ paper-trading** enabled for this *special event* on the
   actual contest ProgramGarden account after 2026-10-19?
3. Is custom CodeNode, private strategy plugin, Python file upload,
   GitHub source import, or external HTTP broker/analysis bridge allowed
   by the contest runtime? Does the *AI chatbot* ingest a private repository?
4. Is ProgramGarden cloud execution included with the participant coupon,
   and can it execute sandboxed custom code + outbound requests?
5. How are the required weekly trades counted (two "net buys"/round-trips
   vs simply two buy/sell transactions)? Contest article states
   weekly net buys twice; user's FAQ screenshot says at least two trades.
   Do not silently assume equivalence.
6. Exact eligible contract format, contest currency/starting balance,
   exchange market session, commission $1 **per side** and whether
   flat-to-flat scoring includes open-position MDD.
7. Can native PG stop/target and bracket/OCO be placed in CME DEMO
   before unattended mode? Does broker auto-cancel when service crashes?

**Do not fabricate answers**. Work should gather organizer written
clarification and leave contested gates explicitly BLOCKED until resolved.

## Operational separation: researcher AI vs trader AI

- **Research/planning assistant** (Work, outside market hours):
  propose factor candidates, run expensive backtests, explain results,
  create new challenger code, save OOS scorecards and test logs.
  No privileged authority to reconfigure a running trade.
- **Live strategy selector** (autonomous runtime):
  at each bar/event, choose from a list of approved, versioned,
  conservative strategies or FLAT, using timely PIT features.
  No ad hoc learning that raises risk or changes order semantics.
- **Execution risk machine**:
  hard independent validation under broker's real position and
  market-data entitlements; rejects any missing/mismatched data.
  Single-active-executor, strict idempotency and controlled halt.

## ProgramGarden app chatbot prompt

Paste `PG_CHAT_PROMPT.md` into the competition app's AI editor **after**
Work has generated, validated and summarized the route-specific portable
artifacts. If no file-upload/GitHub connector is offered by ProgramGarden,
pasting the prompt + public-safe typed JSON/strategy rules is the fallback,
not a claim that the full GitHub project was copied.

