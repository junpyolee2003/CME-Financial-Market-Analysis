"""Step4 protective supervision: never confuse stopping new entries with flattening.

Pure decision boundary over independently attested broker state. Does not
submit cancel/exit orders and never labels an unverified flat account as safe.
"""
from __future__ import annotations
from dataclasses import dataclass

@dataclass(frozen=True)
class BrokerProtectionSnapshot:
    """Facts supplied by the broker observation layer, not ProgramGarden."""
    account_identity_verified: bool = False
    complete_order_pages: bool = False
    complete_position_pages: bool = False
    order_state_reconciled: bool = False
    position_state_reconciled: bool = False
    pending_order_count: int | None = None
    open_position_count: int | None = None
    protective_orders_verified: bool = False
    protective_manager_active: bool = False
    unresolved_remote_commands: int | None = None

def protective_disposition(*, control_active: bool, evidence: BrokerProtectionSnapshot):
    if type(control_active) is not bool or not isinstance(evidence,BrokerProtectionSnapshot):
        raise TypeError("CONTROL_AND_BROKER_SNAPSHOT_REQUIRED")
    blockers=[]
    for key in ("account_identity_verified","complete_order_pages","complete_position_pages",
                "order_state_reconciled","position_state_reconciled"):
        if getattr(evidence,key) is not True: blockers.append(key.upper()+"_MISSING")
    for key in ("pending_order_count","open_position_count","unresolved_remote_commands"):
        v=getattr(evidence,key)
        if type(v) is not int or v<0: blockers.append(key.upper()+"_UNKNOWN")
    if type(evidence.unresolved_remote_commands) is int and evidence.unresolved_remote_commands>0:
        blockers.append("REMOTE_COMMAND_RECONCILIATION_REQUIRED")
    exposure_unknown=bool(blockers)
    exposure_known=not exposure_unknown and (evidence.pending_order_count>0 or evidence.open_position_count>0)
    if exposure_known and (not evidence.protective_manager_active or not evidence.protective_orders_verified):
        blockers.append("PROTECTIVE_MANAGEMENT_NOT_ATTESTED")
    safe_flat=not blockers and not exposure_known
    status=("FLAT_VERIFIED" if safe_flat else
            "ACTIVE_PROTECTION_ATTESTED" if not blockers else
            "BLOCKED_EXPOSURE_OR_PROTECTION_UNVERIFIED")
    return {
        "status":status,
        "new_entries_allowed_by_control":control_active,
        "new_entries_safe":False,  # separate signed release is always required
        "confirmed_flat":safe_flat,
        "existing_exposure_protected":bool(exposure_known and not blockers),
        "requires_operator_recovery":bool(blockers),
        "reasons":sorted(set(blockers)),
        "order_transmissions":0,
    }
