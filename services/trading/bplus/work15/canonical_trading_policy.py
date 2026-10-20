"""Single canonical strategy contract for MNQ Work15 integration.

References existing causal technical logic; this is a policy contract, not
an invented technical strategy or an order release. Fixed 1-lot legacy rules
are not authoritative. Size comes from verified broker funds and risk.
"""
from dataclasses import dataclass
from .dynamic_sizing import BrokerSizingFacts, StrategyRiskLimits, calculate_mnq_quantity
from ..technical import features, library_candidates

POLICY_ID="MNQ_WORK15_CANONICAL_TECHNICAL_AI_V1"
TECHNICAL_FEATURES=("ma","fibonacci","atr14","causal_trendlines","macd","bb")
STOP_ATR_MULTIPLE=1.5
TARGET_ATR_MULTIPLE=3.0

class CanonicalPolicyBlocked(ValueError):
    pass

def technical_context(completed_bars):
    """One source for MA/Fibonacci/ATR: existing causal completed-bar engine."""
    snapshot=features(completed_bars)
    if snapshot.get("status")!="COMPLETED_BAR_DESCRIPTIVE":
        raise CanonicalPolicyBlocked("COMPLETED_TECHNICAL_HISTORY_REQUIRED")
    if not all(k in snapshot for k in TECHNICAL_FEATURES):
        raise CanonicalPolicyBlocked("TECHNICAL_FEATURES_INCOMPLETE")
    return {"policy_id":POLICY_ID,"technical":snapshot,
            "candidates":library_candidates(completed_bars),
            "fibonacci_entry_gate_specified":False,
            "execution_permitted":False}

def sized_candidate_facts(facts:BrokerSizingFacts,limits:StrategyRiskLimits):
    """Unlimited by any arbitrary one-contract default.

    Broker margin, risk budget and separately approved exposure policy remain
    binding. No quantity is inferred from a technical indicator alone.
    """
    result=calculate_mnq_quantity(facts,limits)
    return {"policy_id":POLICY_ID,**result}

def manifest():
    return {"policy_id":POLICY_ID,
            "technical_engine":"services.trading.bplus.technical",
            "technical_features":list(TECHNICAL_FEATURES),
            "research_entry_families":["TREND","BREAKOUT","PULLBACK","MEAN_REVERSION","EVENT"],
            "existing_research_stop_atr_multiple":STOP_ATR_MULTIPLE,
            "existing_research_target_atr_multiple":TARGET_ATR_MULTIPLE,
            "fibonacci_entry_gate_specified":False,
            "sizing_engine":"services.trading.bplus.work15.dynamic_sizing",
            "fixed_one_contract_rule":False,
            "order_permission":False}
