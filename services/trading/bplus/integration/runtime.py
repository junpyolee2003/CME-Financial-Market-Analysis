"""Independent data/model/strategy/safety/environment state for MNQ research.

Technical and Gold functions are reused; this evaluator never submits orders.
An external mode is descriptive only: this release has no authorized transport.
"""
from dataclasses import asdict, dataclass
from datetime import timedelta
import math
import re
from ..technical import features, library_candidates
from ..quant.contract import timestamp
from ..validation import content_hash
from .portable import scoped_permissions

MODES = ('RESEARCH', 'BACKTEST', 'OFFLINE_PAPER', 'DEMO', 'LIVE')


def bars_payload(history):
    return [{**asdict(bar), 'close_time': bar.close_time.isoformat()} for bar in history]


@dataclass(frozen=True)
class ExecutionSafety:
    ledger_integrity: bool = False
    owner_fence: bool = False
    orders_known: bool = False
    position_reconciled: bool = False
    loss_limit_ok: bool = False
    protection_ok: bool = False
    duplicate_request: bool = False

    def blockers(self):
        reasons = [key.upper() for key, value in asdict(self).items()
                   if key != 'duplicate_request' and value is not True]
        if self.duplicate_request is not False: reasons.append('DUPLICATE_REQUEST')
        return reasons


def evaluate(history, *, contract, asof, mode='RESEARCH', news=None, model=None, safety=None):
    if mode not in MODES: raise ValueError('EXPLICIT_ENVIRONMENT_MODE_REQUIRED')
    now = timestamp(asof); blocks = []; history = tuple(history)
    if not re.fullmatch(r'MNQ[FGHJKMNQUVXZ]\d{2}', contract): blocks.append('MNQ_CONTRACT_REQUIRED')
    previous = None
    for bar in history:
        try:
            t = timestamp(bar.close_time.isoformat())
            values = (bar.open, bar.high, bar.low, bar.close)
            if any(type(v) not in (float, int) or not math.isfinite(v) or v <= 0 or abs(v/.25-round(v/.25)) > 1e-8 for v in values):
                raise ValueError('INVALID_OHLC_TICK')
            if bar.low > min(bar.open, bar.close) or bar.high < max(bar.open, bar.close): raise ValueError('INVALID_OHLC')
            if type(bar.volume) not in (int, float) or not math.isfinite(bar.volume) or bar.volume < 0: raise ValueError('INVALID_VOLUME')
            if t > now or (previous is not None and t <= previous): raise ValueError('FUTURE_OR_REVERSED_PRICE')
            previous = t
        except (ValueError, TypeError, AttributeError): blocks.append('INVALID_PRICE_HISTORY'); break
    if not history: blocks.append('PRICE_MISSING')
    if history and not blocks and mode != 'BACKTEST' and (now-timestamp(history[-1].close_time.isoformat())).total_seconds() > 600:
        blocks.append('PRICE_STALE')
    technical = features(history) if not blocks else {'status': 'QUARANTINED_PRICE'}
    healthy = not blocks
    complete = healthy and technical.get('status') != 'INSUFFICIENT_HISTORY'
    if healthy and not complete: blocks.append('PRICE_WARMUP')
    news = news or {'state': 'MISSING', 'events': [], 'context_direction': None}
    news_ready = news.get('state') == 'AVAILABLE' and bool(news.get('events'))
    candidates = library_candidates(history) if complete else []
    # Conflicting price hypotheses are not resolved by an arbitrary list order.
    sides = {c['side'] for c in candidates}
    selected = candidates[0] if len(sides) == 1 and candidates else None
    conflict = len(sides) > 1
    model = model or {}
    model_ready = model.get('loaded') is True and model.get('inputs_complete') is True
    model_clock_reasons = []
    if model.get('forecast') is not None:
        try:
            if timestamp(model['forecast']['decision_time_utc']) > now:
                raise ValueError('MODEL_FORECAST_FUTURE')
        except (ValueError, KeyError, TypeError):
            model_ready = False; model_clock_reasons.append('MODEL_FORECAST_CLOCK_INVALID')
    strategies = {
        'PRICE_TECHNICAL': {'calculation_enabled': complete, 'candidate_count': len(candidates),
                            'required_inputs': ['price'], 'reasons': list(blocks)},
        'PRICE_NEWS_CONFIRMATION': {'calculation_enabled': complete and news_ready,
            'candidate_count': sum(c['side'] == news.get('context_direction') for c in candidates) if news_ready else 0,
            'required_inputs': ['price', 'news'], 'reasons': list(blocks) + ([] if news_ready else ['NEWS_UNAVAILABLE'])},
        'FROZEN_MODEL': {'calculation_enabled': complete and model_ready,
            'required_inputs': ['price', 'model_features'],
            'reasons': list(blocks) + model_clock_reasons + ([] if model_ready else ['MODEL_OR_FEATURES_UNAVAILABLE']),
            'inference_executed': model.get('inference_executed') is True},
    }
    safety = safety or ExecutionSafety(); safety_blocks = safety.blockers()
    permission_inputs = {'price_processed': healthy, 'technical_ready': complete,
        'news_ready': news_ready, 'model_ready': model_ready, 'proposal_present': bool(selected),
        'safety': asdict(safety), 'mode': mode}
    permissions = scoped_permissions(permission_inputs)
    identity = content_hash({'at': asof, 'contract': contract,
        'history': bars_payload(history) if healthy else {'quarantined': blocks}, 'selected': selected})
    proposal = None
    if selected:
        proposal = {**selected, 'contract': contract, 'entry_reference': history[-1].close,
            'strategy_id': 'RESEARCH_PRICE_'+selected['family'], 'version': 'work7.research.v1',
            'setup_id': 'research-setup-'+identity, 'signal_id': 'research-signal-'+identity,
            'release_status': 'RESEARCH', 'news_confirmed': news_ready and selected['side'] == news.get('context_direction')}
    result = {'version': 'work7.strategy.scoped.v1', 'contract': contract, 'asof_utc': asof,
        'DATA_HEALTH': {'price_processed': healthy, 'price_reasons': blocks,
                        'news_state': news.get('state'), 'clock_policy': 'LS_CHICAGO_END_RESEARCH_ACCEPTED_20261018'},
        'MODEL_READINESS': {'loaded': model.get('loaded') is True, 'inputs_complete': model.get('inputs_complete') is True,
            'version': model.get('version'), 'performance_approved': model.get('performance_approved') is True,
            'research_calculation_allowed': model_ready, 'new_inference_executed': model.get('inference_executed') is True,
            'research_forecast': model.get('forecast')},
        'STRATEGY_READINESS': strategies,
        'EXECUTION_SAFETY': {'checks': asdict(safety), 'new_order_blockers': safety_blocks},
        'ENVIRONMENT_APPROVAL': {'mode': mode, 'research_or_offline': mode in ('RESEARCH', 'BACKTEST', 'OFFLINE_PAPER'),
            'external_order_authorized': False, 'reason': 'NO_EXTERNAL_TRANSPORT_OR_OPERATOR_APPROVAL'},
        'technical': technical, 'price_candidates': candidates, 'signal_conflict': conflict,
        'proposal': proposal,
        'permission_inputs': permission_inputs, 'permissions': permissions,
        'offline_fake_order_eligible': permissions['offline_fake_request_allowed'],
        'external_order_permitted': False, 'execution_permitted': False,
        'approved_models': 0, 'approved_strategies': 0}
    result['state_hash'] = content_hash(result)
    return result
