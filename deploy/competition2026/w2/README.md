# W2 local hybrid and deployment preparation

Status: `CLOUD_HOSTING_PENDING_COUPON`. No paid resource, cloud host, container,
remote durable volume or multi-host failover has been provisioned/tested.
ProgramGarden hosted runtime and external order transport are not validated.

The coordinator reuses W1Runtime, BPlusEngine/RiskGate and the exact
BPlusFakeBroker. NQ and other instruments cannot be order targets. Every RPC
response contains execution_permitted=false. Existing research model approval,
Stage 1, E0 -6%/-10%, integer quantity, OCO, reconciliation and C+ gates remain.
No account, LS DEMO, real broker, credentials, webhook or promotion integration.

## Finite local commands

Use the project interpreter and run from repository root. Initialize only a NEW
explicit offline research ledger; a missing production ledger must be blocked.

```sh
python -m services.trading.bplus.w2 preflight
python -m services.trading.bplus.w2 init --ledger /durable/research.sqlite3 --role RETROSPECTIVE --owner bootstrap
python -m services.trading.bplus.w2 status --ledger /durable/research.sqlite3
python -m services.trading.bplus.w2 run --ledger /durable/research.sqlite3 --role RETROSPECTIVE --owner active --seconds 600 --status-path /durable/active.json
python -m services.trading.bplus.w2 standby --ledger /durable/research.sqlite3 --role RETROSPECTIVE --owner standby --seconds 600 --status-path /durable/standby.json
```

Initialization itself owns a 30-second lease; wait for its expiry before starting
the active. A real source/model policy must be pinned at initialization using
`--source-hash` and `--model-policy-hash`, then supplied unchanged to each owner.
No approved/live strategy is implied by these pins. Explicit QA registry is only
available through Python tests, never added automatically by CLI.

A local capability file may contain a randomly generated ephemeral capability
(32+ characters), file mode 0600, outside source control. It is not an account key.
Add `--capability-file PATH --port 8765 --destination /durable/snapshots` to the
active/standby commands to prepare the loopback-only /w2/v1 endpoint. Both owners
must refer to the same local capability and ledger; only the lease winner binds.
No capability is printed in receipts. ProgramGarden HTTPRequestNode calls this
endpoint outside CodeNode; CodeNode has no network/state access. STATUS is
read-only; PROCESS/KILL/SNAPSHOT request intents and final writes check fencing.
PROCESS request id must equal MarketEvent.identity. STATUS responses are fresh.
Protection ticks retain priority while model callbacks execute outside the lock.

A kill RPC persists the local engine halt and cancels only fake pending intents.
It does not flatten a position without a valid protective mark. Existing hard
stop/TP continues when later actual/synthetic local ticks arrive. `kill` CLI is
for an offline owner after lease expiry; for an active process use the loopback
KILL RPC, never a second direct writer. `--stop-path` is a filesystem shutdown
signal, not liquidation. All CLI runs are finite (maximum 86400 seconds).

## Durability and recovery

Local SQLite WAL, synchronous=FULL and BEGIN IMMEDIATE are pinned. The metadata
pins include role, actual MNQ contract, source/model-policy hashes, registry,
risk budget, E0, config and journal policy. The local lease token increases on
handoff. After a stale owner resumes, all mutating requests/callbacks recheck its
fence. Ownership covers processes sharing the same SQLite file on one machine.
It does not protect divergent copies, network filesystems or multiple hosts.

Never copy a live main sqlite file alone. Use the SQLite backup API snapshot.
Snapshot destination is a configured private directory and generated request id,
not an arbitrary caller path. Restoration is explicitly reviewed, offline QA,
new path only; it is not automatic live recovery or risk-state rollback approval.
Missing/replaced/damaged ledger and blocked marker require operator review; the
owner latches fatal storage faults and cannot resume merely because a file returns.
No empty ledger recreation, E0 reset, loss reset or uncertain-intent retransmission.

The two local subprocess tests race ownership, kill an active with SIGKILL, and
observe standby takeover with a larger fence. Tests also preserve partial fills,
UNKNOWN intents, OCO/C+, kill/E0 soft/hard states and protect during slow model
work. This evidence applies only to the tested local filesystem/process model.
The initial W1 corruption cause remains unknown; successful fault simulations do
not certify its root cause or a production storage substrate.

## Prepared container/cloud handoff

Dockerfile and compose are unexecuted preparation because no container runtime or
cloud entitlement is available. The image version is fixed, but a reviewed image
digest remains a deployment gate. Compose is Linux single-host and uses a durable
bind mount, read-only root/models, nonroot UID10001, limits, signal grace, health
checks and no added capabilities. Prepare state directory ownership, the explicit
ledger/pins and capability privately before any manual start. Never auto-init.

Container auto-restart is disabled after a ledger fault; a running standby can
take over a dead active on the same healthy volume. Restart of a damaged owner
requires review. Both foreground workers stop after 24 hours and need an approved
host service schedule; no cloud uptime or unattended future observation is claimed.
For a real reviewed deployment, supply the same pinned hash args to both services,
verify volume fsync/permissions/backup/clock/metrics/shutdown, and run host failure
injection. Confirm coupon, host IAM/quota, costs, image digest, data rights/feed and
ProgramGarden-to-local reachability first. A remote ProgramGarden service cannot
reach this host's 127.0.0.1 without a separately reviewed private transport.

No script creates resources, pays, enables live trading, or changes any Oct 19
approval requirement. Structured local status files are monitoring hooks only;
no Slack/email/Telegram alert is sent automatically.
