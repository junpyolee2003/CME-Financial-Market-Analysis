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
