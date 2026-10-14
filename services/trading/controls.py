"""Independent execution boundaries. No credentials or network transport here."""
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

COMPETITION_OPEN = datetime(2026, 10, 19, tzinfo=ZoneInfo('Asia/Seoul'))
COMPETITION_END = datetime(2026, 11, 14, tzinfo=ZoneInfo('Asia/Seoul'))

@dataclass(frozen=True)
class ActivationEvidence:
    explicit_user_approval: bool = False
    cme_entitlement_verified: bool = False
    competition_demo_verified: bool = False
    account_and_orders_reconciled: bool = False
    protection_verified: bool = False
    programgarden_and_rules_verified: bool = False
    single_owner_verified: bool = False
    reviewed_release_verified: bool = False

def broker_mutation_blockers(now: datetime, evidence: ActivationEvidence = ActivationEvidence()) -> tuple[str, ...]:
    """Date and a JSON recommendation cannot grant execution authority."""
    if now.tzinfo is None or now.utcoffset() is None:
        return ('TIMEZONE_REQUIRED',)
    blockers = []
    if now < COMPETITION_OPEN:
        blockers.append('PREOPEN_ORDER_EMBARGO')
    if now >= COMPETITION_END:
        blockers.append('COMPETITION_ENDED')
    for name, value in vars(evidence).items():
        if value is not True:
            blockers.append(name.upper() + '_REQUIRED')
    return tuple(blockers)

class LockedCompetitionBroker:
    """Order-adapter boundary prepared for a later reviewed DEMO integration.

    Intentionally has no HTTP client and cannot be armed by an environment flag.
    A future approved release must implement and verify native broker semantics.
    """
    def submit(self, *args, **kwargs):
        raise PermissionError('BROKER_ORDER_TRANSPORT_NOT_ENABLED')
    def cancel(self, *args, **kwargs):
        raise PermissionError('BROKER_ORDER_TRANSPORT_NOT_ENABLED')
    def modify(self, *args, **kwargs):
        raise PermissionError('BROKER_ORDER_TRANSPORT_NOT_ENABLED')
    def flatten(self, *args, **kwargs):
        raise PermissionError('BROKER_ORDER_TRANSPORT_NOT_ENABLED')
