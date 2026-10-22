"""Fail-closed Work15 LS DEMO operating admission. No source of authority is invented.

Contest eligibility is already user-confirmed; these are *operational* checks
needed for safe orders. Caller must use authenticated broker observations, not
self-declared ProgramGarden flags. Read-only Work15 never calls this entry.
"""
from __future__ import annotations
from dataclasses import dataclass,asdict
import hashlib,json
from datetime import datetime,timezone
from decimal import Decimal,InvalidOperation
import re,math

class LiveAdmissionBlocked(PermissionError):pass

@dataclass(frozen=True)
class LiveAdmission:
    scope:str="DISABLED"
    operator_approved:bool=False
    strategy_release_approved:bool=False
    account_identity_verified:bool=False
    all_pages_verified:bool=False
    positions_reconciled:bool=False
    orders_reconciled:bool=False
    fills_reconciled:bool=False
    cash_and_equity_verified:bool=False
    provider_clock_verified:bool=False
    active_contract_roll_verified:bool=False
    tc_stream_verified:bool=False
    restart_recovery_verified:bool=False
    risk_limits_verified:bool=False
    protective_exit_verified:bool=False
    emergency_stop_verified:bool=False
    expected_contract:str=""
    expected_trade_date:str=""
    approved_until_utc:str=""
    initial_equity_usd:float=0.0
    current_equity_usd:float=0.0
    max_order_quantity:int=1

FLAGS=("operator_approved","strategy_release_approved","account_identity_verified",
       "all_pages_verified","positions_reconciled","orders_reconciled",
       "fills_reconciled","cash_and_equity_verified","provider_clock_verified",
       "active_contract_roll_verified","tc_stream_verified",
       "restart_recovery_verified","risk_limits_verified",
       "protective_exit_verified","emergency_stop_verified")
CONTRACTS=("MNQZ26","MNQH27","MNQM27","MNQU27")

def verify_live_admission(evidence,op,block,journal,*,now=None):
    if not isinstance(evidence,LiveAdmission) or op not in ("NEW","AMEND","CANCEL"):
        raise LiveAdmissionBlocked("MISSING_OPERATIONAL_ATTESTATION")
    if evidence.scope!="LS_PAPER_ONLY" or any(getattr(evidence,k) is not True for k in FLAGS):
        raise LiveAdmissionBlocked("PAPER_OPERATING_GATES_INCOMPLETE")
    e0,e=evidence.initial_equity_usd,evidence.current_equity_usd
    if (type(e0) not in (int,float) or type(e) not in (int,float)
        or not math.isfinite(e0) or not math.isfinite(e)
        or e0<=0 or e<=0 or e<=e0*0.94):
        raise LiveAdmissionBlocked("SIX_PERCENT_SOFT_DRAWDOWN_OR_INVALID_EQUITY")
    if evidence.expected_contract not in CONTRACTS or not re.fullmatch(r"20[0-9]{6}",evidence.expected_trade_date):
        raise LiveAdmissionBlocked("BROKER_CONTRACT_OR_DATE_UNVERIFIED")
    now=now or datetime.now(timezone.utc)
    try:until=datetime.fromisoformat(evidence.approved_until_utc.replace("Z","+00:00"))
    except (ValueError,AttributeError) as exc:raise LiveAdmissionBlocked("APPROVAL_EXPIRY_MISSING") from exc
    if until.tzinfo is None or not 0<(until-now).total_seconds()<=60:
        raise LiveAdmissionBlocked("OPERATIONAL_PROOF_EXPIRED")
    if not hasattr(block,"model_dump"):raise LiveAdmissionBlocked("SDK_BLOCK_REQUIRED")
    raw=block.model_dump(mode="python")
    if raw.get("IsuCodeVal")!=evidence.expected_contract or raw.get("OrdDt")!=evidence.expected_trade_date:
        raise LiveAdmissionBlocked("TRADE_DATE_OR_CONTRACT_MISMATCH")
    if raw.get("FutsOrdTpCode")!={"NEW":"1","AMEND":"2","CANCEL":"3"}[op]:
        raise LiveAdmissionBlocked("ORDER_ACTION_MISMATCH")
    if op in ("NEW","AMEND"):
        if raw.get("BnsTpCode") not in ("1","2"):
            raise LiveAdmissionBlocked("BUY_SELL_ENUM_INVALID")
        if (raw.get("AbrdFutsOrdPtnCode") if op=="NEW" else raw.get("FutsOrdPtnCode"))!="2":
            raise LiveAdmissionBlocked("LIMIT_ONLY")
        if (type(evidence.max_order_quantity) is not int or evidence.max_order_quantity<1
            or type(raw.get("OrdQty")) is not int or not 1<=raw['OrdQty']<=evidence.max_order_quantity):
            raise LiveAdmissionBlocked("SIGNED_QUANTITY_LIMIT_EXCEEDED")
        try:price=Decimal(str(raw["OvrsDrvtOrdPrc"]))
        except (InvalidOperation,ValueError,TypeError,KeyError) as exc:
            raise LiveAdmissionBlocked("INVALID_PRICE") from exc
        if not price.is_finite() or price<=0 or price%Decimal("0.25"):
            raise LiveAdmissionBlocked("MNQ_PRICE_OFF_TICK")
    if op in ("AMEND","CANCEL") and not raw.get("OvrsFutsOrgOrdNo"):
        raise LiveAdmissionBlocked("ORIGINAL_ORDER_ID_REQUIRED")
    state=journal.state()
    if state.get("kill") is not False or state.get("unknown_count")!=0:
        raise LiveAdmissionBlocked("BROKER_JOURNAL_HALTED_OR_UNRECONCILED")
    raw=json.dumps(asdict(evidence),sort_keys=True,separators=(",",":")).encode()
    expected=hashlib.sha256(raw).hexdigest()
    if state.get("approved_evidence_digest")!=expected:
        raise LiveAdmissionBlocked("SIGNED_OPERATOR_PROOF_DOES_NOT_MATCH_THIS_ORDER")
    return True

