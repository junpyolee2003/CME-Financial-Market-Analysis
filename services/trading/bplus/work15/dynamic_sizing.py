"""Work15 MNQ DEMO dynamic position sizing: pure fail-closed risk calculation.

Consumes broker-attested available funds, per-contract margin, existing exposure
and operator-approved risk limits. Does not read an account or submit orders.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_FLOOR

class SizingBlocked(ValueError):
    pass

def money(value, name):
    if isinstance(value, bool):
        raise SizingBlocked(name+'_INVALID')
    try:
        v=Decimal(str(value))
    except (InvalidOperation,ValueError,TypeError):
        raise SizingBlocked(name+'_INVALID') from None
    if not v.is_finite() or v<0:
        raise SizingBlocked(name+'_INVALID')
    return v

@dataclass(frozen=True)
class BrokerSizingFacts:
    available_funds_usd: object
    initial_margin_per_contract_usd: object
    existing_position_contracts: int
    pending_entry_contracts: int
    # Broker account and product/margin figures must be independently verified.
    account_verified: bool = False
    margin_verified: bool = False
    positions_verified: bool = False
    orders_verified: bool = False

@dataclass(frozen=True)
class StrategyRiskLimits:
    risk_budget_usd: object  # None = no per-trade risk-budget cap
    stop_distance_points: object
    tick_value_per_point_usd: object
    round_trip_cost_per_contract_usd: object
    margin_reserve_usd: object
    # Exposure ceiling is a separately approved portfolio limit, NOT '1'.
    max_total_contracts: int | None  # None: signed broker-margin-maximum policy
    risk_policy_approved: bool = False

def calculate_mnq_quantity(facts:BrokerSizingFacts, limits:StrategyRiskLimits)->dict:
    if not isinstance(facts,BrokerSizingFacts) or not isinstance(limits,StrategyRiskLimits):
        raise SizingBlocked('FACTS_AND_LIMITS_REQUIRED')
    if not all((facts.account_verified is True,facts.margin_verified is True,
                facts.positions_verified is True,facts.orders_verified is True,
                limits.risk_policy_approved is True)):
        raise SizingBlocked('BROKER_FACTS_OR_RISK_POLICY_UNVERIFIED')
    for name in ('existing_position_contracts','pending_entry_contracts'):
        v=getattr(facts,name)
        if type(v) is not int or v<0:raise SizingBlocked(name.upper()+'_INVALID')
    if limits.max_total_contracts is not None and (type(limits.max_total_contracts) is not int or limits.max_total_contracts<1):
        raise SizingBlocked('MAX_TOTAL_CONTRACTS_INVALID')
    available=money(facts.available_funds_usd,'AVAILABLE_FUNDS')
    margin=money(facts.initial_margin_per_contract_usd,'MARGIN_PER_CONTRACT')
    reserve=money(limits.margin_reserve_usd,'MARGIN_RESERVE')
    risk=(None if limits.risk_budget_usd is None else money(limits.risk_budget_usd,'RISK_BUDGET'))
    stop=money(limits.stop_distance_points,'STOP_DISTANCE')
    point_value=money(limits.tick_value_per_point_usd,'POINT_VALUE')
    fees=money(limits.round_trip_cost_per_contract_usd,'ROUND_TRIP_COST')
    if margin==0 or stop==0 or point_value==0:
        raise SizingBlocked('ZERO_MARGIN_STOP_OR_POINT_VALUE')
    at_risk_per_contract=stop*point_value+fees
    headroom=max(Decimal(0),available-reserve)
    # available_funds_usd is assumed already net of existing margin usage;
    # existing/pending exposure is enforced separately by approved position cap.
    margin_cap=int((headroom/margin).to_integral_value(rounding=ROUND_FLOOR))
    risk_cap=(None if risk is None else
              int((risk/at_risk_per_contract).to_integral_value(rounding=ROUND_FLOOR)))
    exposure_cap=(None if limits.max_total_contracts is None else
        max(0,limits.max_total_contracts-facts.existing_position_contracts-
            facts.pending_entry_contracts))
    ceilings=[margin_cap]
    if risk_cap is not None:ceilings.append(risk_cap)
    if exposure_cap is not None:ceilings.append(exposure_cap)
    quantity=min(ceilings)
    return {'quantity':quantity,'margin_limit_contracts':margin_cap,
            'risk_limit_contracts':risk_cap,'risk_budget_cap_enabled':risk is not None,
            'exposure_limit_contracts':exposure_cap,
            'per_contract_risk_usd':str(at_risk_per_contract),
            'margin_reserve_usd':str(reserve),'execution_permitted':False,
            'requires_independent_broker_admission':True}
