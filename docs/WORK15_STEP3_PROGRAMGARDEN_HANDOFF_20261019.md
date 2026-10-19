# Work15 step 3 — ProgramGarden existing workflow handoff (2026-10-19)

## Ownership
- Google Cloud Work15 FastAPI: data, research inference, ProgramGarden control-lease endpoints.
- Existing ProgramGarden workflow: operator UI; explicitly invokes control endpoints.
- Broker command journal and signed paper admissions: separate and NOT enabled by ProgramGarden lease.
- Preserve the two existing user ProgramGarden projects. Do not recreate LS account or OAuth.

## Cloud service API (all require existing bearer token)
- GET /v1/control/status — passive inspection
- POST /v1/control/start with {"workflow_id":"work15-primary"} — one new lease; returns generation
- POST /v1/control/heartbeat with {"workflow_id":"work15-primary","generation":<returned integer>} — renewal
- POST /v1/control/stop with {"workflow_id":"work15-primary","generation":<returned integer>} — explicit stop
- If the ProgramGarden process is stopped or crashes, no renewal occurs. Lease expires within 45 seconds.
- Work15 order submission STILL requires independent broker reconciliation and signed paper admission.
- If multiple instances or services are configured, they must share ONE control database and enforce single writer before considering any trade enablement.

## Existing ProgramGarden workflow wiring needed (application-only)
1. In the user's existing 'JPLEE의 AI 자동매매 알고리즘' project, inspect the currently saved graph and version. Do not overwrite it on an unverified version conflict.
2. Configure the existing workflow StartNode path to call /v1/control/start ONCE, only after an explicit user click; preserve the previous health/snapshot/infer/journal research flow.
3. Save returned generation and workflow_id for heartbeat and stop. Confirm whether the ProgramGarden runtime can schedule heartbeat while the workflow is running and invoke stop on its stop-button event; do not assume the UI stop event runs a CodeNode. If not supported, rely on lease expiry, clearly label the behavior and do not claim immediate remote stop.
4. Display /v1/control/status; do not claim lease state authorizes a broker order.
5. Verify that start/stop requests cannot be replayed by retries; existing HTTPRequestNode resilience retry should stay disabled.
6. The screenshot evidence showed application edit version rejected and stopped workflow. Resolve the actual application version selection in Work/browser before claiming project saved.
7. No actual order nodes are to be added to a second owner. Broker execution remains Cloud Work15 only, and is a separate step 4.

## Acceptance after application changes
- One existing ProgramGarden workflow run begins a lease and sees its own generation.
- Heartbeat renews it, OR if no continuing execution is supported, state automatically expires.
- Stop marks it inactive OR expiries safely after the last heartbeat; never misrepresent TTL as immediate remote stop.
- No double order execution, no model/ledger edits, no LS reauthentication, no broker order tests.
- One VM SSH acceptance script: bash scripts/work15_step3_integrated_acceptance.sh
- UI click and workflow run verification are separate from SSH and cannot be established by unit tests alone.

## Operational caution
The Cloud service currently retains research execution_permitted=false; these endpoints do not turn on automatic LS DEMO trades. The actual price/quote-based execution loop, position synchronization, broker risk admission and protective exits belong in step 4, which must be complete before live paper release.


## Addendum — observed 2026-10-19 VM and ProgramGarden v3

Existing project v3 saved with 25 nodes and 24 edges; its /control/start response guard BLOCKED. ProgramGarden application has not exposed the exact raw response; heartbeat and stop remain unproven. VM's work15-ai.service PID running, port 8765 returned **unauthenticated HTTP 401**. This only establishes HTTP reachability and bearer enforcement, NOT whether the control route is installed or whether the v3 stored credential is correct. The GitHub source route alone does not prove running code. Do not recreate the workflow, login, API credential, or broker account.

### Exact existing-app v3 mapping to inspect in Work mode
- HTTP request node: POST HTTPS origin + `/v1/control/start`, body JSON `{"workflow_id":"work15-primary"}`; existing Work15 service bearer secret reference (do not paste secret in chat).
- Request success vs data response: inspect the provider's actual success wrapper, HTTP status, response JSON and error field. The server returns `{"status":"CONTROL_LEASE_CREATED","control":{"workflow_active":true,"generation":N,"broker_execution_permitted":false},...}` on success.
- Don't reject the start result because `execution_permitted=false` or `broker_execution_permitted=false`: these flags must remain false for *research control*. Require exact status `CONTROL_LEASE_CREATED`, truthy `control.workflow_active`, positive integer generation, and a fresh response timestamp.
- HTTP 401 means service bearer authentication failed; 404 means route not deployed; 409 means lease conflict or wrong payload; 5xx indicates service error. A transport exception is distinct from an HTTP response. Report safe code only, never show tokens.
- Heartbeat request body: `{"workflow_id":"work15-primary","generation":N}`, response `CONTROL_LEASE_RENEWED`. Do not assume a CodeNode runs repeatedly unless ProgramGarden offers an actual supported recurring mechanism. A one-shot workflow cannot maintain the 45-second lease.
- Stop request body same as heartbeat, response `CONTROL_STOPPED`. Confirm whether ProgramGarden Stop button emits a request; if not, it only stops heartbeat and server expires its lease in up to 45 seconds. Do not label that immediate remote stop.
- Status response: `CONTROL_STATUS` with `control.workflow_active`. GET alone cannot prove start or stop.
- Preserve all 14 original research nodes/13 edges; don't add a second execution/order owner.

### One accepted browser execution after complete application edits
Use existing v3 and one controlled research-only Run. Capture for each of start/heartbeat/status/stop: node-level HTTP status, safe response.status, safe control.status, generation; whether stop was delivered or only lease expired; actual persisted project version. No DEMO order. If the raw response is inaccessible, declare specific blocker instead of blanket success or guessing a Cloud fault.

### Deployment caution
The existing VM test script only makes unauthenticated probes, so 401 is NOT confirmation of control endpoint version. A single, operator-authorized authenticated GET status (with token from existing service secret management, without printing it) would distinguish 200 CONTROL_STATUS / 404 / 401; do not add repeated SSH probes or exfiltrate environment variables.
