"""Translate research-stable REST bars to Work15-shaped, explicitly unverified drafts.

No HTTP submission, ledger mutations or order methods.
"""
from datetime import datetime,timezone
from services.trading.bplus.work15.contracts import ObservationBatch
from services.trading.bplus.work15.features import validate_observation

def draft_unverified_observations(stability, *, contract="MNQZ26", received_at=None):
    if stability.get("status")!="RESEARCH_STABILITY_ONLY":
        return {"status":"BLOCKED","reason":"NO_STABLE_REST_BARS","execution_permitted":False}
    if received_at is None or received_at.tzinfo is None:
        return {"status":"BLOCKED","reason":"RECEIPT_CLOCK_REQUIRED","execution_permitted":False}
    received_at=received_at.astimezone(timezone.utc)
    observations=[]
    for bar in stability.get("stable_bars",[]):
        row={k:bar[k] for k in ("open","high","low","close","volume")}
        row.update(kind="bar",contract=contract,source="LS_DEMO",
                   start_at=bar["start_at"],received_at=received_at.isoformat(),
                   completed=True,actual_contract=True,
                   provider_clock_verified=False,roll_verified=False)
        observations.append(row)
    if not observations:
        return {"status":"BLOCKED","reason":"NO_STABLE_REST_BARS","execution_permitted":False}
    payload=ObservationBatch(observations=observations,execution_permitted=False)
    for obs in payload.model_dump()["observations"]:
        try:
            validate_observation(obs,received_at)
        except ValueError as exc:
            if str(exc)!="CLOCK_OR_ROLL_NOT_VERIFIED":
                return {"status":"BLOCKED","reason":"OTHER_INPUT_GUARD","execution_permitted":False}
        else:
            return {"status":"BLOCKED","reason":"UNEXPECTED_UNVERIFIED_ADMISSION","execution_permitted":False}
    return {"status":"DRAFT_ONLY_NOT_SUBMITTED","count":len(observations),
            "observations":payload.model_dump()["observations"],
            "provider_clock_verified":False,"roll_verified":False,"execution_permitted":False}
