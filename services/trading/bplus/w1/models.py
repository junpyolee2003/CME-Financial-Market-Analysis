"""Read-only R1 saved-model inference on the exact, previously exposed WFO rows.

This adapter never fits a learner, imports native pickles or grants approval.
Historical source receipts remain unknown; these are retrospective forecasts.
"""
import gzip
import json
import math
from functools import lru_cache
from pathlib import Path
from ..quant.core_ml.portable import research_predict as core_predict, core_digest
from ..quant.core_ml.exposure import assert_unexposed, assert_training_archive_only
from ..quant.r1.portable import combine
from ..technical import library_candidates
from ...core import Bar
from .contracts import envelope, timestamp

KINDS = ('ridge', 'logistic', 'lightgbm', 'xgboost')
FAMILIES = ('TREND', 'BREAKOUT', 'PULLBACK', 'MEAN_REVERSION', 'EVENT')
VERSION = 'w1.saved_r1.v1'


def _read(path):
    return json.loads(Path(path).read_text())


def _hash_checked(obj, field):
    if core_digest({k: v for k, v in obj.items() if k != field}) != obj.get(field):
        raise ValueError('W1_' + field.upper() + '_MISMATCH')
    return obj


def validate_feature_rows(rows):
    """Bind actual feature contents, not only their asserted hash strings."""
    previous = None
    for row in rows:
        features = _hash_checked(row['features'], 'feature_vector_hash')
        at = timestamp(row['decision_time_utc'])
        if (features['decision_time_utc'] != row['decision_time_utc'] or
                row.get('contract') != 'MNQZ26' or
                previous is not None and at <= previous):
            raise ValueError('W1_UNIQUE_SORTED_MNQ_FEATURE_CLOCK_REQUIRED')
        previous = at


@lru_cache(maxsize=4)
def _study(path):
    path = Path(path)
    plan = _hash_checked(_read(path / 'plan.json'), 'plan_hash')
    report = _hash_checked(_read(path / 'report.json'), 'report_hash')
    if report['plan_hash'] != plan['plan_hash'] or report.get('approved_models') != 0:
        raise ValueError('W1_R1_RESEARCH_LINEAGE_REQUIRED')
    with gzip.open(path / 'development_rows.jsonl.gz', 'rt') as f:
        rows = [json.loads(line) for line in f]
    validate_feature_rows(rows)
    assert_unexposed(rows)
    assert_training_archive_only(rows)
    data_hash = core_digest([{'at': r['decision_time_utc'],
                             'feature_hash': r['features']['feature_vector_hash'],
                             'labels': r['labels']} for r in rows])
    if data_hash != plan['data_hash']:
        raise ValueError('W1_R1_DEVELOPMENT_DATA_HASH_MISMATCH')
    index = {r['decision_time_utc']: r for r in rows}
    bundles = {}
    final = {}
    for h in (5, 15, 60):
        for kind in KINDS:
            name = f'{h}_CFA8_{kind}'
            b = _hash_checked(_read(path / 'models' / (name + '.json')), 'model_hash')
            if b['kind'] != kind or b['horizon_minutes'] != h:
                raise ValueError('W1_MODEL_IDENTITY_MISMATCH')
            if b.get('scope') != 'EXPLORATORY_RETROSPECTIVE' or b.get('release_status') != 'RESEARCH' or b.get('execution_permitted') is not False:
                raise ValueError('W1_RESEARCH_BUNDLES_ONLY')
            final[f'{h}:{kind}'] = b
            for i, fold in enumerate(plan['folds']):
                b = _hash_checked(_read(path / 'fold_models' / name / (str(i) + '.json')), 'model_hash')
                if b['kind'] != kind or b['horizon_minutes'] != h:
                    raise ValueError('W1_OUTER_MODEL_IDENTITY_MISMATCH')
                if b.get('scope') != 'EXPLORATORY_RETROSPECTIVE' or b.get('release_status') != 'RESEARCH' or b.get('execution_permitted') is not False:
                    raise ValueError('W1_OUTER_RESEARCH_BUNDLES_ONLY')
                if set(fold['train_times']) & set(fold['eval_times']):
                    raise ValueError('W1_TRAIN_EVAL_OVERLAP')
                if timestamp(b['calibration_label_end_utc']) >= min(map(timestamp, fold['eval_times'])):
                    raise ValueError('W1_MODEL_CALIBRATION_NOT_BEFORE_EVALUATION')
                bundles[(i, h, kind)] = b
    return {'plan': plan, 'report': report, 'rows': rows, 'index': index,
            'bundles': bundles, 'final': final}


def validate_study(study_path):
    """Validate all 84 JSON bundles, without using final bundles on training past."""
    s = _study(str(Path(study_path).resolve()))
    return {'version': VERSION, 'development_rows': len(s['rows']),
            'final_models_validated': len(s['final']), 'outer_models_validated': len(s['bundles']),
            'final_models_inferred_on_training_past': 0,
            'source_plan_hash': s['plan']['plan_hash'], 'source_report_hash': s['report']['report_hash'],
            'source_data_hash': s['plan']['data_hash'], 'execution_permitted': False}


def forecast_set(row, fold_index, study_path):
    """Twelve actual saved outer-model inferences plus three same-target means.

    Only a byte-equivalent frozen feature snapshot at its original WFO timestamp
    is accepted. Passing a final-bundle path or a training/old holdout row fails.
    """
    s = _study(str(Path(study_path).resolve()))
    if type(fold_index) is not int or not 0 <= fold_index < len(s['plan']['folds']):
        raise ValueError('W1_EXACT_OUTER_FOLD_REQUIRED')
    at = row['decision_time_utc']
    if at not in s['plan']['folds'][fold_index]['eval_times']:
        raise ValueError('W1_ROW_OUTSIDE_FROZEN_OUTER_EVALUATION')
    if row.get('contract') != 'MNQZ26' or row['features'] != s['index'][at]['features']:
        raise ValueError('W1_ORIGINAL_MONTH_AND_FEATURE_SNAPSHOT_REQUIRED')
    forecasts = {f'{h}:{k}': core_predict(s['bundles'][(fold_index, h, k)], row['features'])
                 for h in (5, 15, 60) for k in KINDS}
    ensembles = {str(h): combine([forecasts[f'{h}:{k}'] for k in KINDS],
                                'SAME_TARGET_EQUAL_MEAN', s['plan']['plan_hash'])
                 for h in (5, 15, 60)}
    env = [envelope('ModelForecast', p, role='RETROSPECTIVE', contract=row['contract'],
                    decision_time_utc=at, source_id='R1_FROZEN_OUTER_MODEL', source_hash=p['model_hash'],
                    event_time_utc=at, available_at_utc=at, received_at_utc=None,
                    identity=p['prediction_hash']) for p in list(forecasts.values()) + list(ensembles.values())]
    result = {'version': VERSION, 'forecasts': forecasts, 'ensembles': ensembles,
              'envelopes': env, 'decision_time_utc': at,
              'feature_vector_hash': row['features']['feature_vector_hash'], 'fold_index': fold_index,
              'source_plan_hash': s['plan']['plan_hash'], 'historical_receipt_verified': False,
              'execution_permitted': False}
    return {**result, 'forecast_set_hash': core_digest(result)}


def _bars(history, decision):
    out = []
    for b in history:
        bar = b if isinstance(b, Bar) else Bar(timestamp(b['decision_time_utc']),
                b['open'], b['high'], b['low'], b['close'], b['volume'])
        if timestamp(bar.close_time.isoformat()) > timestamp(decision):
            raise ValueError('W1_FUTURE_TECHNICAL_HISTORY')
        out.append(bar)
    if any(b.close_time <= a.close_time for a, b in zip(out, out[1:])):
        raise ValueError('W1_ORDERED_TECHNICAL_HISTORY_REQUIRED')
    return out


def strategy_candidates(row, forecasts, history=()):
    """Five strategy hypotheses. Numeric expectation is not a validated LCB.

    All families keep G0..G5 absent and RESEARCH status; existing selector must
    reject them regardless of the forecast value or technical confirmation.
    """
    at = row['decision_time_utc']
    if forecasts['decision_time_utc'] != at or forecasts['feature_vector_hash'] != row['features']['feature_vector_hash']:
        raise ValueError('W1_CANDIDATE_SNAPSHOT_MISMATCH')
    p = forecasts['ensembles']['15']
    bars = _bars(history, at)
    if bars and bars[-1].close_time != timestamp(at):
        raise ValueError('W1_CURRENT_COMPLETED_TECHNICAL_BAR_REQUIRED')
    technical = library_candidates(bars, event_state='UNCERTAIN') if bars else []
    price = bars[-1].close if bars else None
    atr = row['features']['values'].get('5m.atr14')
    sign = 1 if p['raw_return_prediction'] > 0 else -1
    side = 'LONG' if sign == 1 else 'SHORT'
    context = {h: (1 if forecasts['ensembles'][h]['raw_return_prediction'] > 0 else -1)
               for h in ('5', '60')}
    cost = 3.0  # Two $1 commission sides plus two 1-tick MNQ slippage sides.
    result = []
    for family in FAMILIES:
        signal = next((x for x in technical if x['family'] == family and x['side'] == side), None)
        stop = math.ceil(1.5 * atr / .25) * .25 if atr and atr > 0 else None
        target = math.floor(3 * atr / .25) * .25 if atr and atr > 0 else None
        expected = sign * p['raw_return_prediction'] * price * 2 - cost if price else None
        uncertainty = (p['return_interval90'][1] - p['return_interval90'][0]) * price if price else None
        adverse = p['adverse_fraction'][side] * price * 2 if price else None
        candidate = {'strategy_id': 'W1_' + family, 'version': 'w1.strategy.v1', 'family': family,
            'decision_time_utc': at,
            'side': side, 'release_status': 'RESEARCH', 'operating_status': 'NORMAL',
            'approval_scope': 'EXPLORATORY_RETROSPECTIVE', 'release_evidence_hash': None, 'gates': {},
            'approved_regimes': [], 'signal_valid': bool(signal) and not p['out_of_distribution'],
            'metric_unit': 'R_NET_OF_COSTS', 'horizon_minutes': 15,
            'net_lcb_r': None, 'cvar_loss_r': None, 'mdd_fraction': None,
            'uncertainty_r': None, 'correlation_penalty_r': None, 'churn_penalty_r': None,
            'research_expected_net_usd_one_contract': expected, 'research_round_trip_cost_usd': cost,
            'research_adverse_usd_one_contract': adverse,
            'research_interval_envelope_half_width_usd': uncertainty,
            'research_interval_is_validated_lcb': False,
            'research_utility_usd': expected - .25 * (adverse or 0) - .25 * (uncertainty or 0) if expected is not None else None,
            'stop_points': stop, 'target_points': target, 'technical_signal': signal,
            'context_horizon_signs': context, 'cross_horizon_returns_averaged': False,
            'forecast': p, 'model_hash': p['model_hash'], 'feature_vector_hash': p['feature_vector_hash'],
            'setup_id': core_digest({'at': at, 'family': family, 'feature': p['feature_vector_hash']}),
            'event_data_status': 'UNAVAILABLE_NO_ACTUAL_NEWS_HISTORY' if family == 'EVENT' else 'NOT_REQUIRED',
            'execution_permitted': False}
        result.append(candidate)
    return result

