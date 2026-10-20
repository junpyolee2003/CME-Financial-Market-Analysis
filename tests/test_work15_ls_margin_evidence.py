from datetime import datetime, timezone, timedelta
import pytest
from services.trading.bplus.work15.ls_margin_evidence import verified_mnq_initial_margin
from services.trading.bplus.work15.dynamic_sizing import SizingBlocked

NOW=datetime(2026,10,21,0,0,tzinfo=timezone.utc)

def proof(**override):
    values=dict(source="LS_DEMO_CONTRACT_INITIAL_MARGIN",
        broker_verified=True,contract="MNQZ26",currency="USD",
        basis="PER_CONTRACT_INITIAL",amount_usd="2750",
        observed_at=NOW.isoformat())
    values.update(override)
    return values

def test_valid_typed_margin():
    assert str(verified_mnq_initial_margin(proof(),expected_contract="MNQZ26",now=NOW))=="2750"

@pytest.mark.parametrize("changes",[
    {"broker_verified":False},
    {"source":"POSITION_CONSIGNMENT_MARGIN"},
    {"contract":"MNQU26"},
    {"currency":"KRW"},
    {"basis":"TOTAL_POSITION_MARGIN"},
    {"amount_usd":"NaN"},
    {"amount_usd":"0"},
    {"observed_at":"2026-10-20T23:45:00+00:00"},
    {"observed_at":"2026-10-21T00:00:01+00:00"},
    {"observed_at":"2026-10-21T00:00:00"},
])
def test_unverified_margin_is_blocked(changes):
    with pytest.raises(SizingBlocked):
        verified_mnq_initial_margin(proof(**changes),expected_contract="MNQZ26",now=NOW)
