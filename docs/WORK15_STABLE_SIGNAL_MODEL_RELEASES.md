# Work15 fixed signal contract and model releases

ProgramGarden's model-facing input stays `GET /v1/programgarden/signal`.
Only the following seven fields are needed to interpret the model candidate:

| Field | Fixed meaning |
|---|---|
| signal | BUY, SELL or HOLD |
| contract | Exact MNQ quarterly contract, never continuous NQ |
| quantity | HOLD=0; candidate=1; no automatic size increase |
| command_id | Immutable candidate identity; HOLD=null |
| stop_points | Positive distance in index points; HOLD=null |
| target_points | Positive distance in index points; HOLD=null |

Model IDs, feature hashes and release hashes stay on Cloud. They must not be
conditions in ProgramGarden. Existing Bearer authentication, response freshness
and broker/order authorization remain mandatory. A `RESEARCH_SIGNAL` candidate
with `order_authorized=false` and `execution_permitted=false` is not permission
to call a ProgramGarden order node. No trading admission is enabled here.

## Model register / activate / rollback

Configure `WORK15_MODEL_RELEASE_REGISTRY` in the existing AI service environment
to an owner-writable `work15_model_releases.sqlite` path. It is optional: without
it, the existing `--assets` and `--case` continue to select the current model.
This setting creates metadata only; it does not install models or create a worker.

Register the current baseline before a replacement, so rollback has an explicit
registered target. Use only locally trusted, already-delivered artifact directories.
Never upload joblib models to ProgramGarden or publish private weights.

```bash
.venv-work15/bin/python -m services.trading.bplus.work15.model_releases \
  --registry /PATH/work15_model_releases.sqlite register \
  --release-id BASELINE --assets /PATH/EXISTING_ASSETS \
  --manifest-sha256 EXPECTED_64_CHARACTER_SHA256 \
  --case-id FROZEN_CASE_ID --source-commit FULL_40_CHARACTER_GIT_COMMIT

.venv-work15/bin/python -m services.trading.bplus.work15.model_releases \
  --registry /PATH/work15_model_releases.sqlite activate \
  --release-id BASELINE --expected-current NONE
```

Register a new version the same way, then activate it with
`--release-id NEW_VERSION --expected-current BASELINE`. The existing AI loop
reloads it under the inference lock. Manifest and selected golden prediction
checks must pass before replacing the in-memory model. Failure returns HOLD;
it does not silently mix model versions, reset journals or clear a circuit.

Rollback is the same CLI with `rollback --expected-current NEW_VERSION`.
The registry atomically returns to the previous registered version. Concurrent
activation with an unexpected active ID is rejected. The source commit records
the compatible Cloud feature implementation; new feature code is deployed to
Cloud through GitHub, preserving this HTTP contract and ProgramGarden graph.

Snapshots and inference cache keys include the model release and manifest hash.
An old-model snapshot cannot be inferred by the new model. Rollback can reuse
the original immutable cache/command identity rather than replaying an order.

## Existing exposure

The existing single-owner broker journal stores `entry_risk` by command_id
before the existing SDK transmission boundary. Its stop/target distances,
horizon, inference and model release are immutable. Changing an existing
command's plan latches the journal instead of overwriting its protection.
Model activation/rollback never updates this table. Restart retains the plan
and retains the existing restart kill latch.

`pinned_protection.levels_for_confirmed_fill` calculates tick-aligned exit levels
from that entry plan and a separately confirmed broker fill. It never uses the
active model or treats an ACK as a fill. A position with no saved entry plan
requires explicit reconciliation; it must not adopt a newly deployed model's stop.

The live SDK session owner, broker fill reconciler and continuously running
protective manager are still required integrations. These changes do not claim
that those operational integrations have been installed or tested on the VM.

## Current API repair / deployment

`scripts/work15_apply_signal_release_fix.sh` tests only changed HTTP/versioning
behavior with stubbed model I/O, restarts the existing AI service, and prints one
authenticated runtime result plus existing receiver classifications. It does
not retrain, reload all archived models, send orders, create a worker, restart
the other three services, or clear a pre-existing circuit. The old signal 503
may have latched `INTERNAL_SERVICE_ERROR`; inspect and explicitly recover the
known fault before expecting inference. Do not erase the journal or automatically
clear an unknown fault.

OVC/o3103 evidence remains non-executable until provider clock and contract-roll
facts are verified. A shared evidence path fixes visibility, not that certification.
