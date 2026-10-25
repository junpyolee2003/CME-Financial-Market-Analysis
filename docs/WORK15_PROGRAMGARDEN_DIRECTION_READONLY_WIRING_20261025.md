# ProgramGarden direction-only wiring (Work15, 2026-10-25)

## Ownership
- VM: collect price/news/macro, run frozen P/PN/PM/PMN models, retain last true direction and its original model timestamp, answer read-only HTTP requests.
- ProgramGarden: own all actions concerning orders, entry, exit, quantity, risk, stops, account and position. Never derive order authorization from this HTTP response.
- Do **not** connect the direction result to Work15's legacy claim, execute, broker, or order-preview paths.

## Existing read-only endpoint
GET `/v1/programgarden/direction`
Header `Authorization: Bearer <WORK15_SERVICE_TOKEN>`
Polling interval: 30 seconds.
Must use the **existing reachable HTTPS exposure to VM**; `127.0.0.1:8765` is only accessible within VM and cannot be supplied as an externally reachable URL.

ProgramGarden response-field mapping:
- `model_direction`: `LONG` or `SHORT`, or `null` before any valid inference.
- `model_time`: original actual decision timestamp, retained across market closure.
- `computed_at`: original inference computation timestamp; retained when cached.
- `prediction_fresh`: `true` for current/reused same candle; `false` for older last-valid result.
- `status`: `DIRECTION_AVAILABLE`, `DIRECTION_CACHED` or `DIRECTION_UNAVAILABLE`.
- `ready`: whether the API has any genuine model direction, NOT an authorization to trade.
- `generated_at`: time HTTP response was generated; this is *not* the model time.
- `valid_until`: generic HTTP envelope 30-second response TTL; it is **not** a guarantee that the cached forecast is fresh.
- `execution_permitted` is always `false` from this direction endpoint, because the VM never authorizes orders.

Mapping:
- `model_direction == "LONG"` -> ProgramGarden receives LONG direction as data.
- `model_direction == "SHORT"` -> ProgramGarden receives SHORT direction as data.
- `model_direction is null` -> no model direction is available.
- Keep `model_time` and `prediction_fresh` on the ProgramGarden side to distinguish a new prediction from replay of the old forecast.
- Polling an unchanged `model_time` does not indicate a new prediction and should not automatically trigger repeat entries. Order behavior remains wholly owned by ProgramGarden.

## Connectivity and missing items
VM service is confirmed locally on `127.0.0.1:8765`. This document does not claim the existence of a working public reverse proxy, accessible URL, or ProgramGarden node configuration.
Before editing ProgramGarden, identify the actual existing external endpoint that is being used and verify it forwards to the **direction** path. Do not expose a raw authenticated inference port to the public internet or log its bearer token.
No ProgramGarden project mutation was performed here.
