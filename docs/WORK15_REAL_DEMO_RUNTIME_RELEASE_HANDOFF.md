# Work15 operational DEMO broker wiring — release checklist

Branch: `work15-programgarden-model-inference-20261018`.

## Code already connected
- The long-running `work15-ai` FastAPI shadow loop reads current frozen inference and PG TTL control, then creates a candidate with `candidate_from_inference`. It never invokes LS SDK.
- `execution_coordinator.py` composes `Work15CloudOrderLoop` with a broker evidence provider and independent protective manager. It cannot dispatch without both.
- `LSDEMOAdapter.execute_with_attested_gate` is the existing last SDK transmission boundary. The broker journal is single-owner, restart kill-latched, unknown response never auto-retried.

## Exact external integrations not present in repository runtime
1. An authenticated LS DEMO session owner already active in the actual Cloud environment, with correct account scope and provider metadata. Do not create duplicate login/SDK/ProgramGarden projects.
2. Broker evidence provider: fresh authorized quote and LIMIT price on 0.25 tick, server time, current MNQ roll, broker position/order/fill/cash all-pages independent reconciliation, same-account provenance, external signed operator release, and accurate broker-side enum/date block. Never fabricate proof flags from `CIDBQ*` zero rows or 00707.
3. Protective manager: independently live regardless of PG start/stop, tracks orders/fills/position, can submit evidenced cancel and exit through the same single-owner journal, and reconciles uncertain fills/restart. Must be able to protect existing exposure before NEW orders.
4. Worker owner systemd wiring: exactly ONE broker owner (not another ProgramGarden order node), same command journal and PG control file, no secret logging, fails closed on restart.
5. PG Stop semantics: direct stop if supported; otherwise expiry <=45s after heartbeat loss. Neither guarantees cancelling in-flight orders, so independent protective manager remains active.
6. Official user-approved paper order, broker ACK, TC3 execution, position reconciliation, protective exit, flat confirmation, and no duplicate on restart are the evidence for 'auto trading works'. Do not claim success from 31 unit tests or an HTTP 401 alone.

## What the existing final SSH command does
`bash scripts/work15_step4_integrated_acceptance.sh` tests local modules, prints active units, checks HTTP reachability. With `WORK15_APPLY_AI_RESTART=1` restarts only `work15-ai`. It does **NOT** create missing authenticated broker adapters or test orders.

Do not request more identical SSH tests. Next execution requires an actual Cloud/ProgramGarden environment session to inspect current broker SDK credential/session ownership and map the existing real adapter to the two interfaces. In ChatGPT Work mode, use cloud computer to inspect and edit that owner; do not merely produce another research-only node graph. If access or authorization unavailable, report exactly that blocker.


## 2026-10-20 source-level blocker confirmation

Source inspection on the deployed owner architecture reveals two separate data feeds:
- `scripts.work15_shadow_receiver` captures LS OVC candidates, but deliberately does **not** POST to `/v1/observations` because exchange/provider clock and live MNQ contract roll are unverified. It is not a validated executable 1m market data feed.
- `scripts.work15_research_shadow` obtains read-only historical bar data, explicitly marks `production_ready=false`, and does not stage the Work15 production ledger.

Thus `work15-ai` can be active and the code's research-to-candidate branch deployed but have **no accepted production observations** and produce no operational candidate. The four active systemd units cannot prove order readiness. The platform's paper order authorization is a separate concern from paid CME market data subscription status.

The `GET /v1/operations/status` server implementation now reports accepted-production-observation presence and these missing dependencies as named blockers rather than reporting a successful order pipeline. This is passive status; it does not contact the broker, assert account flat, reconfigure LS OAuth, or send orders.

No raw live broker SDK session or broker authority has been integrated into the production `work15-ai` process. A genuine DEMO order is unsafe until the production observation certification, authoritative private broker reconciliation, and independent protective exit manager are implemented, installed, and verified. Do not simply flip `execution_permitted` or create a second unmanaged SDK owner.
