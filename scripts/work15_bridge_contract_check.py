"""Offline Work15 integration contract check; never submits unverified observations."""
from datetime import datetime,timedelta,timezone
from pydantic import ValidationError
from services.trading.bplus.work15.contracts import ObservationBatch
from services.trading.bplus.work15.features import validate_observation

def verify_uncertified_bar_is_rejected():
    at=datetime(2026,10,19,0,0,tzinfo=timezone.utc)
    row=dict(kind="bar",contract="MNQZ26",source="LS_DEMO",
             start_at=at.isoformat(),received_at=(at+timedelta(minutes=1)).isoformat(),
             completed=True,actual_contract=True,provider_clock_verified=False,
             roll_verified=False,open=24000.,high=24000.,low=24000.,close=24000.,volume=1.)
    # Structure is compatible; provenance must NOT pass the service's real validator.
    payload=ObservationBatch(observations=[row],execution_permitted=False)
    try:
        validate_observation(payload.model_dump()["observations"][0],at+timedelta(minutes=2))
    except ValueError as e:
        if str(e)!="CLOCK_OR_ROLL_NOT_VERIFIED":
            raise
        return {"contract":"PASS","provenance_guard":"PASS","execution_permitted":False}
    raise AssertionError("FAIL_OPEN_UNVERIFIED_BAR")

if __name__=="__main__":
    print(verify_uncertified_bar_is_rejected())
