"""LS DEMO protective cancel / flatten dispatcher.

Runs in the same SDK owner as the entry dispatcher. It never derives a position
from an order acknowledgement, AI prediction, or 00707/empty broker response.
Inputs must come from an independent position/fill reconciler and the provider's
official SDK block builder. The transport is the existing signed, durable,
single-attempt LSDEMOAdapter boundary (never retry an uncertain command).
Protection is NOT disabled by ProgramGarden STOP.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from .ls_demo_sdk_adapter import LSDEMOAdapter
from .ls_live_admission import LiveAdmission

class ProtectiveExecutionBlocked(PermissionError):
    pass

@dataclass(frozen=True)
class ProtectiveAction:
    """One independently attested broker protection action."""
    kind: str                 # CANCEL or EXIT
    contract: str
    broker_order_no: str      # required for CANCEL
    broker_position_id: str   # required for EXIT
    position_side: str        # BUY / SELL (held position)
    quantity: int
    reconciliation_id: str
    account_verified: bool
    position_verified: bool
    orders_verified: bool
    fills_verified: bool
    pages_verified: bool
    exit_limits_verified: bool

def command_key(action: ProtectiveAction) -> str:
    raw="|".join((action.kind,action.contract,action.broker_order_no,
                  action.broker_position_id,action.position_side,
                  str(action.quantity)))
    return hashlib.sha256(("WORK15_PROTECT_V1|"+raw).encode()).hexdigest()

class ProtectiveExecutor:
    def __init__(self, adapter: LSDEMOAdapter):
        if not isinstance(adapter, LSDEMOAdapter):
            raise TypeError("LS_DEMO_ADAPTER_REQUIRED")
        self.adapter=adapter

    async def dispatch(self, action: ProtectiveAction, *, sdk_block: Any,
                       admission: LiveAdmission):
        if not isinstance(action, ProtectiveAction):
            raise ProtectiveExecutionBlocked("BROKER_ACTION_REQUIRED")
        if action.kind not in ("CANCEL","EXIT"):
            raise ProtectiveExecutionBlocked("PROTECTION_ACTION_UNSUPPORTED")
        if not all(getattr(action,key) is True for key in
                   ("account_verified","position_verified","orders_verified",
                    "fills_verified","pages_verified","exit_limits_verified")):
            raise ProtectiveExecutionBlocked("BROKER_PROTECTION_FACTS_REQUIRED")
        if (not isinstance(admission, LiveAdmission) or (type(action.quantity) is not int or action.quantity<1) or action.contract!=admission.expected_contract
            or admission.scope!="LS_PAPER_ONLY"
            or not isinstance(action.reconciliation_id,str)
            or len(action.reconciliation_id)<16):
            raise ProtectiveExecutionBlocked("PROTECTION_SCOPE_INVALID")
        if not hasattr(sdk_block,"model_dump"):
            raise ProtectiveExecutionBlocked("BROKER_SDK_BLOCK_REQUIRED")
        block=sdk_block.model_dump(mode="python")
        if block.get("IsuCodeVal")!=action.contract or block.get("OrdQty")!=action.quantity:
            raise ProtectiveExecutionBlocked("CONTRACT_MISMATCH")
        if action.kind=="CANCEL":
            if not action.broker_order_no or block.get("OvrsFutsOrgOrdNo")!=action.broker_order_no:
                raise ProtectiveExecutionBlocked("ORIGINAL_BROKER_ORDER_REQUIRED")
            operation="CANCEL"
        else:
            if not action.broker_position_id or action.position_side not in ("BUY","SELL"):
                raise ProtectiveExecutionBlocked("POSITION_ID_AND_SIDE_REQUIRED")
            # LS: 1=SELL, 2=BUY. Closing a long must SELL, never add a long.
            if block.get("BnsTpCode")!=("1" if action.position_side=="BUY" else "2"):
                raise ProtectiveExecutionBlocked("EXIT_MUST_REVERSE_HELD_SIDE")
            if block.get("OrdQty")!=action.quantity:
                raise ProtectiveExecutionBlocked("EXIT_QUANTITY_MISMATCH")
            # A closing order uses NEW because the LS SDK exposes no general
            # 'close position' transaction; exact broker response must attest
            # net exposure reduction. No opening without a position ID.
            operation="NEW"
        # This intentionally uses the existing journal / signed admission
        # checks and halts after each attempted remote command.
        return await self.adapter.execute_with_attested_gate(
            operation, command_key(action), sdk_block, gate=admission)

