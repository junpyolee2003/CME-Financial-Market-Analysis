"""Adapt independently verified broker sizing data to Work15's pure calculator.

CIDBQ03000 EvalAssetAmt is not sufficient evidence of buying power.
This adapter never guesses available funds, margin or point value, and
never issues account reads or orders.
"""
from collections.abc import Mapping
from .dynamic_sizing import BrokerSizingFacts, StrategyRiskLimits, SizingBlocked, calculate_mnq_quantity

def verified_sizing_from_broker(evidence: Mapping, policy: Mapping) -> tuple[BrokerSizingFacts,StrategyRiskLimits]:
    if not isinstance(evidence,Mapping) or not isinstance(policy,Mapping):
        raise SizingBlocked('BROKER_AND_POLICY_INPUTS_REQUIRED')
    if evidence.get('source')!='LS_DEMO_VERIFIED_BROKER_SIZING':
        raise SizingBlocked('BROKER_SIZING_PROVENANCE_REQUIRED')
    if evidence.get('contract')!=policy.get('contract'):
        raise SizingBlocked('SIZING_CONTRACT_MISMATCH')
    required=('available_funds_usd','initial_margin_per_contract_usd',
              'existing_position_contracts','pending_entry_contracts')
    if any(k not in evidence for k in required):
        raise SizingBlocked('BROKER_SIZING_FIELDS_INCOMPLETE')
    required_policy=('risk_budget_usd','stop_distance_points','tick_value_per_point_usd',
                     'round_trip_cost_per_contract_usd','margin_reserve_usd','max_total_contracts')
    if any(k not in policy for k in required_policy):
        raise SizingBlocked('SIZING_POLICY_FIELDS_INCOMPLETE')
    facts=BrokerSizingFacts(
        evidence['available_funds_usd'],evidence['initial_margin_per_contract_usd'],
        evidence['existing_position_contracts'],evidence['pending_entry_contracts'],
        account_verified=evidence.get('account_verified') is True,
        margin_verified=evidence.get('margin_verified') is True,
        positions_verified=evidence.get('positions_verified') is True,
        orders_verified=evidence.get('orders_verified') is True)
    limits=StrategyRiskLimits(
        policy['risk_budget_usd'],policy['stop_distance_points'],
        policy['tick_value_per_point_usd'],policy['round_trip_cost_per_contract_usd'],
        policy['margin_reserve_usd'],policy['max_total_contracts'],
        risk_policy_approved=policy.get('risk_policy_approved') is True)
    return facts,limits

def calculate_from_verified_broker(evidence:Mapping, policy:Mapping)->dict:
    facts,limits=verified_sizing_from_broker(evidence,policy)
    return calculate_mnq_quantity(facts,limits)
