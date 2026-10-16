# ProgramGarden user board — AI chatbot / workflow architecture review and CME MNQ migration gates
Review date: 2026-10-16 KST

## 2026-10-16 clarification — MNQ contest trading confirmed by user from official LS announcement

The user confirms they **personally verified the competition's official notice** and says **CME MNQ trading is permitted for participants during the 2026-10-19 to 2026-11-13 competition through an LS contest API**. Accept this as settled user-supplied competition rule evidence: do not repeat generic open-source HKEX-only DEMO availability as an argument that MNQ contest trading is unsupported. Generic ProgramGarden public library constraints may still affect **which adapter/ProgramGarden nodes actually connect to the special LS competition DEMO**, not whether MNQ is eligible in the contest. Future integration work verifies concrete transport and operational correctness; it does not reopen the settled contest support question. No external DEMO/real order API requests or activation authorized by this record.

User-supplied board: https://programgarden.com/boards/f19ba471-8206-4e47-897d-50ebc542bd94
Project repo: junpyolee2003/CME-Financial-Market-Analysis, development branch competition-mnq-2026.

> **SOURCE BOUNDARY:** The specific user-linked \`/boards/<id>\` content was **NOT accessible through public retrieval** (page failed/cache miss, possibly authenticated/dynamic). The observations below refer to **public ProgramGarden documentation and the public ProgramGarden GitHub repository**, cross-checked against **our own actual offline PG integration code**. DO NOT claim to have seen or audited the user's individual board, node settings, credential scope, active account, actual cloud run, demo broker transport, or host permissions. To inspect the exact board, the user can later provide a sanitized workflow JSON export, screenshot, or run the Work cloud browser authenticated with their own account; remove tokens and broker secrets. The linked board is a reference, NOT an instruction to turn on or update it.

## 1. Verified public platform architecture

Sources (web pages personally reviewed on 2026-10-16):
- https://docs.programgarden.com/docs/getting-started/what-is-programgarden
- https://docs.programgarden.com/docs/dashboard/ai-assistant/chat-with-ai
- https://docs.programgarden.com/docs/library/nodes/ai-agent-guide
- https://docs.programgarden.com/docs/dashboard/credentials/connect-broker
- https://docs.programgarden.com/docs/library
- https://programgarden.com/
- https://programgarden.com/faq
- https://docs.programgarden.com/docs/dashboard/billing/credits
- https://github.com/programgarden/programgarden (README, public and potentially older than official competition setup)

**Workflow-authoring conversational AI (UI)**: Chat assistant accepts strategy/data/conditions/action natural-language instructions, proposes or places/modifies node workflows on an editor canvas, and documents review of symbol, order size, stop/TP before actual execution. It is a **workflow configuration UI**, not proof that our trained B+ model's numerical inference or broker authorization is already wired. The app's AI chat credits are documented separately from cloud workflow execution entitlements.

**Workflow runtime (structured DSL)**: Python ProgramGarden library supports workflow JSON with \`nodes\`, \`edges\`, \`credentials\`, and \`notes\`; named nodes, typed links and expression interpolation (\`{{ nodes.<id>.<port> }}\`). General \`main\` DAG edges define execution dependencies; \`ai_model\` connects \`LLMModelNode -> AIAgentNode\`; \`tool\` exposes e.g. historical/market/account/news nodes to a runtime AI agent. Auto-iteration can occur when source emits arrays, requiring careful MNQ one-contract uniqueness and idempotence checks. Python entrypoints \`WorkflowExecutor\` (whole graph) and \`NodeRunner\` (one node). Public library includes strategy/community plugins and \`CodeNode\` Python sandbox subprocess. A CodeNode can implement our deterministic inference/selector but has runtime/library/permission restrictions; complete heavy model training should happen outside each live market tick on an appropriate worker/VM.

**Runtime AI Agent != UI authoring chatbot:** \`LLMModelNode\` attaches model API; \`AIAgentNode\` can call tool nodes and generate structured suggestions. The public node guide prohibits direct real-time AI-agent connection without \`ThrottleNode\`; default cooldown 60 sec / max_tool_calls10 / timeout60 sec. Agent described as stateless across executions. Thus do not rely on a runtime LLM prompt to continuously track protective MNQ stops, infer exchange fill state or override RiskGate; AI-text confidence is not calibrated trade probability. News LLM extraction should be asynchronous/versioned and distinct from trading decision.

**Code/Dry-run behavior:** public GitHub README shows \`WorkflowExecutor.validate()\` then \`WorkflowExecutor.execute(w, context_params={"dry_run": True, "max_cycles":1})\`. **There is no \`WorkflowExecutor.dry_run()\` method.** Order/messaging/real-time nodes return mock results in documented dry run. The public README notes order-node retries disabled by default to avoid accidental duplicate orders; confirm concrete installed PG version and stricter single-leader safety in our host. A dry run is not proof of live LS broker support, cloud uptime, market semantics, protection order correctness or competition qualification.

**Execution options:** public site documents both desktop local execution and isolated cloud 24h runtime; exact user-specific plan, organizer's reportedly free competition cloud credits/coupons, resource/host quotas and 24h service level remain UNVERIFIED. Use hosted persistent worker with watchdog, reconciliation, immutable log, restart, leader lock, stale-data fail-closed, monitoring/kill. PC power independence required for eventual Axis3 but not yet implemented or authorized. Market closed => monitoring may continue, no illegal outside-session trading. Cloud AI-chat credits differ from workflow subscription credits per docs.

## 2A. USER-REPORTED COMPETITION CME API AVAILABILITY — clarification 2026-10-16

**New user evidence:** The user states the LS Securities competition organizer **has told participants that CME trading via LS API will be enabled during the contest period** (2026-10-19 through 2026-11-13). This is **organizer-reported contest-specific support**, stronger evidence for feasibility than a generic public SDK limitation, **but not yet independently verified through a competition-only DEMO API specification, authenticated permitted account or transport test**. Do not interpret public generic HKEX-only paper mode as proof that the dedicated LS contest cannot support CME MNQ. Conversely, an available LS CME API does not alone prove ProgramGarden hosted `NewOrderNode` or the user's specific board already exposes/authorizes the competition DEMO account.

**Axis3 acceptance after API availability and user authorization:** Obtain the authorized competition DEMO host/base URLs and credential type (never place key/session secret in git), relevant LS TR/order/modify/cancel/query/position subscriptions, exact CME `MNQ` active contract and tick specs, associated demo instrument master, result/error/fill/margin/risk/weekly qualification rules, network/cloud allowlisting and competition time limits. Determine whether ProgramGarden natively supports the organizer-specific DEMO bridge or needs an explicitly permitted contest-only adapter; keep `FakeBroker` until documented G0–G5 and separate user enablement. At final LS submission enforce trusted exact MNQ-only contract allowlist for every entry, exit, stop/TP, amend/cancel. If the actual competition DEMO feature differs from the SDK library, the organizer-specific confirmation governs **after** reproducible acceptance tests, not before. Real-money broker access is strictly prohibited.

## 2. Important DEMO market-coverage uncertainty — must verify, do not assume

**PUBLIC OPEN-SOURCE README / LIBRARY DOC explicitly states overseas futures paper/simulation supports HKEX only, and CME/EUREX normal paper/simulation are not supported (those listed as real trading only).**
References:
- https://docs.programgarden.com/docs/library
- https://github.com/programgarden/programgarden
This may reflect the **ordinary public open-source product**, not a **special competition-only LS DEMO instance/authorized transport**, and may be dated/incomplete; do not conclude that the organizer's MNQ contest is impossible. Do **NOT** reuse real-account CME order clients as a shortcut; user permanently forbids real-account operations. Before Axis3, obtain organizer/ProgramGarden/LS **explicit confirmation that the *actual competition* DEMO environment supports CME MNQ orders** and the required credentials/host/broker node, market data order status updates, stop/TP/modify/cancel/position/transactions, margin and session rules. If not, remain fully offline and request authorized contest-specific adapter directions.

## 3. Mapping to our verified offline code (not currently hosted)

- \`scripts/validate_bplus_programgarden.py\`: actual installed ProgramGarden \`WorkflowExecutor(allow_code_node=True)\`, workflow \`StartNode -> CodeNode\` with portable Python \`policy.portable_decide\`, validate then \`execute(... dry_run: true, max_cycles:1)\`, 12 synthetic parity fixtures, no order/broker/credential nodes. Report explicitly \`hosted_import_verified=false\`, \`external_mutations=0\`, \`full_ml_model_ported=false\`, \`execution_permitted=false\`.
- \`scripts/validate_core_ml_programgarden.py\`: real PG CodeNode with portable tree inference and B+ shadow select/risk, 8 synthetic fixtures including tampered learner, \`NQZ26\` non-MNQ contract, pretraining timestamps. \`allow_code_node=True\` and real installed executor; pure offline dry-run. Report \`broker_nodes=0\`, \`hosted_verified=false\`, \`execution_permitted=false\`.
- \`services/trading/bplus/quant/core_ml/integration.py\`: \`shadow()\` requires exact \`MNQZ26\` research contract and valid price, models always \`release_status=RESEARCH\`, \`signal_valid=false\`, \`side=FLAT\`, \`quantity=0\`, \`execution_permitted=false\` even when candidate scores positive; core ML observations outside approved registry do not become trades. Note future trading support needs broker-verified *active MNQ expiry* as appropriate, not permanent \`MNQZ26\`.
- CI \`38884275056\`: actual PG offline parity 34 cases with synthetic fixtures, **not** hosted cloud broker/contest DEMO connectivity. No verified native broker nodes wired. Prior GitHub commits: \`cfd30839062bbddec8ea867c1b8fe03b064e510f\` code, \`d57717f4bb705f027ac088260602308267abcfab\` report.

## 4. Recommended eventual migration graph (design, not implemented/active)

Data-only forward research remains separate. For later user-authorized contest DEMO integration, prefer:

\`\`\`
[HOSTED CLOCK/SESSION] -> [VERIFIED MNQ BAR/TICK and NQ CONTINUOUS ANALYSIS]
                               -> [PIT FEATURE SNAPSHOT + DATA FRESHNESS]
                               -> [VERSION-PINNED TRAINED QUANT FORECASTS]
                               -> [B+ STRATEGY-LEVEL EXPECTED NET UTILITY]
                               -> [APPROVED-REGISTRY + INDEPENDENT RiskGate]
                               -> [MNQ EXACT SYMBOL/MONTH FINAL ALLOWLIST]
                               -> [CONTEST-ONLY DEMO BROKER ADAPTER] -> [RECONCILIATION]
                                      \---- [STOP/TP/FAILSAFE EMERGENCY PATH]
[FINANCE NLP] -> [timestamped structured signals] --^  (only if data/PIT verified)
[AIAgentNode] -> [human-reviewed analysis/alerts]  (must never bypass RiskGate)
\`\`\`

- The execution graph must be fail-closed whenever market data timestamps, available contract identity, RiskGate, account positions/order status, expired futures month, or competition account authorization are unknown.
- Implement and test whole-system \`Start/Schedule -> MarketData -> CodeNode -> RiskGate -> FakeBroker -> Audit\` in **dry-run only** first; add *no* genuine \`NewOrderNode\` even in future test examples that could fall out of dry-run unexpectedly unless authorization/transport-level guarantees are independently reviewed.
- Future strict allowlist at **final LS/PG order transport** (entry/stop/TP/exit/amend/cancel) must independently reject NQ/full-size and all non-MNQ instruments, despite any LLM or CodeNode output. A README's generic broker connection UI is not permission to enter real-money credentials.
- Cloud 24/7 is a *hosting requirement*, not evidence that PG's per-call agent has continuous memory or that venue trading runs 24 hours without sessions/maintenance.
- LLM calls are discretionary analytics; deterministic fast risk protections and broker-native protective order semantics run on independent path to avoid model/API latency, cooldown and unavailable AI service.
- For the specific user's board, future next evidence required: **sanitized workflow JSON, actual node types/edges, executor model/version, credential *types only*, dry-run status, exact contest MNQ contract availability, hosting entitlement and logs**. Never request credentials or sessions.

## 5. Completion and stage/progress reference

**Current verified overall estimated dev/validation ~55%; S2 Core ML ~75%; Axis3 ~20%.** Recording knowledge of the site does **not** increase engineering progress. Independent current stage R1 data-only forward + real NQ continuous + CFA ML. Future Axis3 R6 cloud+contest DEMO integration cannot be marked PASS until hosted single-worker/cloud, specific CME MNQ contest demo transport, strict contract allowlist, restart/reconciliation, kill/alarms, and G0–G5 user approval are substantiated.

**No live workflow, cloud, broker access, order, position, trade, or publishing has occurred in this review.**
