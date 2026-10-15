# B+ v2 offline execution and recovery

This version is FAKE-only. There is no broker transport, credentials, order node,
activation endpoint or environment switch. Opening day cannot change this.
The legacy one-contract `core.RiskPolicy`, `FakeBroker`, `OrderLedger` and
`decision.schema.json` remain unchanged. `portable.validate_decision` dispatches
explicit v2 snapshots to `decision.bplus.v2.schema.json`; v1 retains its 1 limit.

```bash
python -m pip install -r requirements-mnq.txt 'pytest>=8,<9'
python -m pytest -q tests/trading
python -m services.trading.bplus --output data/runtime/competition2026/bplus-qa.json
```

The CLI runs twice in fresh temporary SQLite databases and verifies identical
transcripts. All fixture approvals, prices, metrics and account fills are
synthetic engineering inputs. No live service is left running by this command.
No real-data strategy is approved. See `bplus_qa_report.json` for the receipt.

For application integration instantiate `BPlusFakeBroker` on a **separate v2
SQLite path**, then `BPlusEngine(broker, registry, fixture=False)`. Feed typed
`Frame`, `Layer`, `PriceBridge` snapshots to `cycle`. These carry complete-bar,
PIT, contract, roll, timestamp and hash evidence. Current `stage1_approved=True`
is explicitly rejected in this release. Normal real-data inputs therefore
produce NO_TRADE while Stage1 is blocked. `fixture=True` additionally requires
all frame roles and release approvals to be SYNTHETIC_QA_ONLY; it is not an
actual-data bypass. A stored registry hash and immutable E0/config prevent a
restart from silently replacing releases or resetting losses.

The owner must renew its SQLite lease before expiry. A new owner can acquire
only after expiry and receives a higher fencing token. Every v2 entry, fill,
cancel, protection change and early exit checks the token in the write
transaction. One-way halt is always allowed. The lease coordinates Python and
PG clients only when they share this exact SQLite database/volume. It is NOT a
distributed multi-host lock service and is insufficient for actual deployment.
The previous v1 `submit` API is disabled on the v2 broker.

Call `on_tick` for immediate protective/account checks; `on_bar` provides
next-bar synthetic fills. Stops win if an OHLC bar reaches both stop and target;
gaps fill at the adverse open plus slippage. Integer partials have independent
lots with frozen fill-based stop/final target distances registered before entry.
Hard exits precede analysis, partial fills and new proposals. Approved early
exit policy/threshold/hash is pinned before entry; time/price/confirmed-bar or
validated thesis/news predicates are checked. Partial early exits are consumed
once. Stop tightening is favorable only, final target cannot be extended.

E0 -6% latches SOFT_PAUSE; -10% permanently latches HARD_LOCKOUT. Gaps may exceed
-10% before the fake emergency fill. Daily 1% loss protection is independently
retained in v2. Consecutive stops reduce/pause; strategy status is separate.
Conditional recovery is FAKE-only and requires reviewed policy evidence,
reconciliation, cooldown, C+ and independent signal, restricted budget, the
matching pause generation, and E0 recovery buffer. None of these activates a
broker. Recovery tuning, costs, margins, ATR coefficients and contract caps are
unapproved research assumptions; E0 and the -6/-10 boundaries are fixed.

After any exit, the next cycle cannot enter before a later complete C+ run
re-evaluates macro/tactical/news and all seven frames. Higher-timeframe source
bars need not magically update every minute: their valid completed bars are
re-evaluated with a new analysis receipt. Used setup/signal IDs persist and
cannot be reused. Confirmation policies/levels/buffers are frozen on first
cross; a setup needs an observed return through its original level before
re-arming. New versions do not change existing lots' exit policy.

`WeeklyRule` defaults RULE_UNVERIFIED and official count null. Order requests
never count. Confirmed execution IDs deduplicate, partial fills group by order
or completed trade according to a separately evidenced rule adapter. The
configured timezone/week boundary and remaining wall time are research-only
until official confirmation. Missing trading-hours coverage leaves remaining
open time unknown. Urgency elevates candidate review, never risk limits or
negative-edge acceptance. Return/MDD score formula is explicitly unverified.

Study plans reuse the existing purged expanding folds, add embargo, compare
prespecified ablation names on a common holdout and seal a plan hash before
write-once holdout consumption. G0-G5 evidence evaluation does not approve a
release. Actual B+ ablations/OOS and calibrated models remain blocked; no
synthetic result may satisfy real approval. Default sample thresholds are
research proposals, not user-approved operating parameters.

ProgramGarden uses its separate dependency environment:

```bash
python -m pip install -r requirements-programgarden.txt
python scripts/validate_bplus_programgarden.py
```

Twelve actual CodeNode dry runs compare the exact portable policy source with
Python. No account/order node or credentials are present. This ports selector
and sizing only; full trained ML, the durable coordinator, hosted import and
contest permissions remain unverified.

Read-only monitor: `GET /api/v1/trading/bplus`; existing `/trading` renders it.
`MNQ_BPLUS_STATE_DIR` selects the directory containing `bplus.sqlite3` for reading.
It does not activate or initialize a broker. Axis1 macro/tactical/news is reused
as descriptive context, with historical PIT false. Yahoo daily indicators are
explicitly auxiliary observation labels, not verified contract closes or orders.
Unknown rules, absence of real approved strategies and source failures remain
visible. No activation API exists.

The existing authenticated `/api/v1/trading/control/halt` now stops both v1 and
v2 local fake runtimes. It cancels known pending remainders and retains
protection/UNKNOWN reconciliation. It never creates a database or calls a broker.
