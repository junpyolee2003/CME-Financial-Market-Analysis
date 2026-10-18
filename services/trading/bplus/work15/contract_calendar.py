"""CME MNQ quarterly expiry / customary roll date diagnostic only.

Calendar calculations do NOT attest LS broker active-contract selection.
No credentials, network requests, trading or model/ledger mutations.
"""
from datetime import date, timedelta
import re

MONTHS = {"H": 3, "M": 6, "U": 9, "Z": 12}

def contract_calendar(symbol: str, asof: date) -> dict:
    match = re.fullmatch(r"MNQ([HMUZ])([0-9]{2})", symbol)
    if match is None or type(asof) is not date:
        raise ValueError("EXACT_MNQ_QUARTER_AND_DATE_REQUIRED")
    month = MONTHS[match.group(1)]
    year = 2000 + int(match.group(2))
    first = date(year, month, 1)
    first_friday = first + timedelta(days=(4 - first.weekday()) % 7)
    expiry = first_friday + timedelta(days=14)
    roll = expiry - timedelta(days=4)
    if asof >= expiry:
        status = "EXPIRED_BLOCK"
    elif asof >= roll:
        status = "ROLL_REVIEW_BLOCK"
    else:
        status = "PRE_ROLL_RESEARCH_ONLY"
    return {
        "symbol": symbol, "asof": asof.isoformat(),
        "standard_expiry_date": expiry.isoformat(),
        "customary_roll_date": roll.isoformat(),
        "status": status, "contract_roll_verified": False,
        "broker_active_contract_verified": False,
        "provider_clock_verified": False, "execution_permitted": False,
    }
