"""Fail-closed in-memory boundary correction for an immutable LS chart staging.

Both reads must independently observe same completed REST bar. Only original
archive's terminal label may be substituted. This is NOT provider attestation.
"""
from datetime import datetime,timezone
from services.trading.bplus.work15.rest_stability import normalize

def verified_boundary(first,second,*,terminal_label,asof):
    if asof.tzinfo is None: raise ValueError("RECEIPT_TIMEZONE_REQUIRED")
    def mapping(rows):
        if len(rows)>2160: raise ValueError("TOO_MANY_BARS")
        found={}
        for i in range(0,len(rows),180):
            part=normalize(rows[i:i+180])
            if set(found)&set(part):raise ValueError("DUPLICATE_HISTORY_LABEL")
            found.update(part)
        return {dt.astimezone(__import__("zoneinfo").ZoneInfo("America/Chicago")).strftime("%Y%m%d%H%M%S"):v
                for dt,v in found.items()}
    a,b=mapping(first),mapping(second)
    if terminal_label not in a or terminal_label not in b:
        raise ValueError("TERMINAL_BAR_NOT_DOUBLE_READ")
    if a[terminal_label]!=b[terminal_label]:
        raise ValueError("TERMINAL_BAR_REVISED_BETWEEN_READS")
    t=datetime.strptime(terminal_label,"%Y%m%d%H%M%S").replace(
        tzinfo=__import__("zoneinfo").ZoneInfo("America/Chicago")).astimezone(timezone.utc)
    if (asof.astimezone(timezone.utc)-t).total_seconds()<120:
        raise ValueError("TERMINAL_BAR_TOO_RECENT")
    return {terminal_label:a[terminal_label]}
