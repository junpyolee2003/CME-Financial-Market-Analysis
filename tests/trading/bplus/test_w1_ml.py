"""Declared synthetic QA only; actual R1 execution is a separate artifact."""
import copy
import gzip
import json
from datetime import timedelta
from pathlib import Path
import pytest
from services.trading.bplus.w1.models import forecast_set, strategy_candidates, validate_study, _study
from services.trading.bplus.w1.research import replay_strategy, _same_path_cost_stress, directional_net_pnl
from services.trading.bplus.w1.contracts import timestamp
from services.trading.bplus.quant.core_ml.portable import core_digest
from services.trading.bplus.policy import select_candidate


@pytest.fixture
def synthetic_study(tmp_path):
    at = '2026-09-02T00:00:00+00:00'
    features = {'decision_time_utc': at, 'values': {'x': .001, '5m.atr14': 2.},
                'missing_mask': {'x': False, '5m.atr14': False},
                'provenance': {n: {'role': 'RETROSPECTIVE_NOT_PIT_VERIFIED', 'available_at': at}
                               for n in ('x', '5m.atr14')},
                'version': 'SYNTHETIC_QA_W1', 'scope': 'EXPLORATORY_RETROSPECTIVE',
                'execution_permitted': False}
    features['feature_vector_hash'] = core_digest(features)
    row = {'decision_time_utc': at, 'features': features, 'contract': 'MNQZ26', 'clean21': True,
           'labels': {str(h): {'label_start_utc': at,
                             'label_end_utc': (timestamp(at)+timedelta(minutes=h)).isoformat(), 'return': .002}
                      for h in (5, 15, 60)}}
    data_hash = core_digest([{'at': at, 'feature_hash': features['feature_vector_hash'], 'labels': row['labels']}])
    plan = {'data_hash': data_hash, 'folds': [{'eval_times': [at], 'train_times': ['2026-09-01T00:00:00+00:00']}],
            'execution_permitted': False}
    plan['plan_hash'] = core_digest(plan)
    report = {'plan_hash': plan['plan_hash'], 'approved_models': 0}
    report['report_hash'] = core_digest(report)
    (tmp_path/'plan.json').write_text(json.dumps(plan))
    (tmp_path/'report.json').write_text(json.dumps(report))
    with gzip.open(tmp_path/'development_rows.jsonl.gz', 'wt') as f:
        f.write(json.dumps(row)+'\n')
    for h in (5, 15, 60):
        for kind in ('ridge', 'logistic', 'lightgbm', 'xgboost'):
            head = {'intercept': .001, 'coef': [0., 0.]}
            b = {'kind': kind, 'horizon_minutes': h, 'version': 'SYNTHETIC_QA_W1',
                 'scope': 'EXPLORATORY_RETROSPECTIVE', 'release_status': 'RESEARCH', 'execution_permitted': False,
                 'calibration_label_end_utc': '2026-09-01T00:00:00+00:00',
                 'feature_version': features['version'],
                 'transform': {'names': ['x'], 'median': [0.], 'lower': [-1.], 'upper': [1.],
                               'mean': [0.], 'scale': [1.]},
                 'class_head': head, 'return_head': head, 'adverse_heads': {'LONG': head, 'SHORT': head},
                 'return_residual_q90': .002, 'calibrator': None}
            b['model_hash'] = core_digest(b)
            folder = tmp_path/'fold_models'/f'{h}_CFA8_{kind}'
            folder.mkdir(parents=True)
            (folder/'0.json').write_text(json.dumps(b))
            (tmp_path/'models').mkdir(exist_ok=True)
            (tmp_path/'models'/f'{h}_CFA8_{kind}.json').write_text(json.dumps(b))
    yield tmp_path, row
    _study.cache_clear()


def test_saved_models_lineage_forecasts_reproducible(synthetic_study):
    path, row = synthetic_study
    validation = validate_study(path)
    assert validation['final_models_validated'] == 12
    assert validation['outer_models_validated'] == 12
    assert validation['final_models_inferred_on_training_past'] == 0
    fs = forecast_set(row, 0, path)
    assert fs == forecast_set(row, 0, path)
    assert len(fs['forecasts']) == 12 and len(fs['envelopes']) == 15
    assert all(p['execution_permitted'] is False for p in fs['forecasts'].values())
    assert all(p['calibrated_probability'] is None for p in fs['ensembles'].values())
    assert all(e['received_at_utc'] is None for e in fs['envelopes'])


def test_training_and_exposed_rows_not_inference_candidates(synthetic_study):
    path, row = synthetic_study
    for at in ('2026-09-01T00:00:00+00:00', '2026-10-08T16:15:00+00:00'):
        with pytest.raises(ValueError, match='OUTSIDE_FROZEN'):
            forecast_set(row | {'decision_time_utc': at}, 0, path)
    with pytest.raises(ValueError, match='EXACT_OUTER'):
        forecast_set(row, True, path)
    with pytest.raises(ValueError, match='MONTH_AND_FEATURE'):
        forecast_set(row | {'contract': 'NQZ26'}, 0, path)
    bad = copy.deepcopy(row)
    bad['features']['values']['x'] = 999.
    with pytest.raises(ValueError, match='FEATURE_SNAPSHOT'):
        forecast_set(bad, 0, path)


def test_candidate_path_does_not_read_future_labels_and_cannot_approve(synthetic_study):
    path, row = synthetic_study
    fs = forecast_set(row, 0, path)
    no_labels = {k: v for k, v in row.items() if k != 'labels'}
    assert fs == forecast_set(no_labels, 0, path)
    a = strategy_candidates(no_labels, fs)
    assert len(a) == 5 and a[-1]['event_data_status'].startswith('UNAVAILABLE')
    assert all(c['net_lcb_r'] is None and c['gates'] == {} and not c['signal_valid'] for c in a)
    assert all(c['research_expected_net_usd_one_contract'] is None for c in a)
    assert select_candidate(a, 'TREND')['selected'] is None
    assert a == strategy_candidates(row | {'labels': {'MALICIOUS_FUTURE': 1e99}}, fs)


def test_future_technical_bar_rejected(synthetic_study):
    path, row = synthetic_study
    b = {'decision_time_utc': '2026-09-02T00:05:00+00:00', 'open': 100., 'high': 101.,
         'low': 99., 'close': 100., 'volume': 10}
    with pytest.raises(ValueError, match='FUTURE_TECHNICAL'):
        strategy_candidates(row, forecast_set(row, 0, path), [b])


def _simulation(n=8):
    start = timestamp('2026-09-02T00:00:00+00:00')
    bars, prepared = [], {}
    for i in range(n):
        at = (start+timedelta(minutes=5*i)).isoformat()
        b = {'decision_time_utc': at, 'open': 101., 'high': 101.5,
             'low': 100.5, 'close': 101.25, 'volume': 20, 'contract': 'MNQZ26',
             'segment_id': 1, 'session_date': '2026-09-02'}
        bars.append(b)
        prepared[at] = [{'family': 'TREND', 'side': 'LONG', 'atr': 2., 'stop_points': 3., 'target_points': 6.,
                        'signal_valid': True, 'technical_signal': {'level': 100.}, 'setup_id': 'synthetic-'+str(i),
                        'research_expected_net_usd_one_contract': 20., 'research_utility_usd': 10.,
                        'research_interval_envelope_half_width_usd': 100.,
                        'forecast': {'out_of_distribution': False}, 'regime': 'SYNTHETIC_QA', 'quality': 'SYNTHETIC_QA'}]
    return bars, prepared


def test_next_open_stop_first_one_position_and_nonincreasing_budget():
    bars, prepared = _simulation()
    # After two completed confirmations, entry in the third bar. Both levels
    # touched in that entry bar: the adverse stop must win.
    bars[2].update(high=120., low=90.)
    a = replay_strategy(bars, prepared, family='TREND')
    b = replay_strategy(bars, prepared, family='TREND', risk_policy='NONINCREASING')
    assert a['trades'][0]['reason'] == 'HARD_STOP_STOP_FIRST'
    assert timestamp(a['trades'][0]['entry_at']) == timestamp(bars[1]['decision_time_utc'])
    assert a['trades'][0]['net_pnl_usd'] < 0
    assert b['trades'][0]['quantity'] <= a['trades'][0]['quantity']
    assert all(x['risk_fraction'] <= .001 for x in b['trades'])
    assert all(x['quantity'] == int(x['quantity']) and x['quantity'] > 0 for x in a['trades'])
    assert a == replay_strategy(bars, prepared, family='TREND')
    assert a['execution_permitted'] is False and a['approved'] is False


def test_gap_cancels_pending_and_no_trade_baseline():
    bars, prepared = _simulation()
    bars[2]['segment_id'] = 99
    for b in bars[2:]: b['segment_id'] = 99
    result = replay_strategy(bars, prepared, family='TREND')
    assert result['blockers']['pending_expired_or_gap'] >= 1
    no_trade = replay_strategy(bars, prepared, family='NO_TRADE')
    assert no_trade['trade_count'] == 0 and no_trade['net_pnl_usd'] == 0
    event = replay_strategy(bars, prepared, family='EVENT')
    assert event['trade_count'] == 0


def test_cost_stress_and_risk_pauses_are_not_bypassed():
    bars, prepared = _simulation(40)
    for i in range(2, 40, 3): bars[i].update(high=120., low=90.)
    result = replay_strategy(bars, prepared, family='TREND')
    assert result['risk_state'] == 'PAUSED'
    assert result['trade_count'] == 3
    assert len({t['signal_id'] for t in result['trades']}) == 3
    stressed = replay_strategy(bars, prepared, family='TREND', cost_multiple=4)
    assert stressed['trades'][0]['net_pnl_usd']/stressed['trades'][0]['quantity'] < result['trades'][0]['net_pnl_usd']/result['trades'][0]['quantity']


def test_unknown_policy_cannot_expand_research_scope():
    bars, prepared = _simulation()
    with pytest.raises(ValueError, match='FROZEN_RESEARCH'):
        replay_strategy(bars, prepared, risk_policy='DOUBLE_AFTER_LOSS')


@pytest.mark.parametrize('mutation,message', [
    ('duplicate', 'ORDERED_UNIQUE'), ('out_of_order', 'ORDERED_UNIQUE'),
    ('off_tick', 'QUARTER_TICK'), ('bad_ohlc', 'VALID_OHLCV'),
    ('nan', 'FINITE_OHLCV'), ('bad_grid', 'COMPLETED_5M_GRID'),
    ('nq', 'MNQ_MONTH_ONLY')])
def test_invalid_or_ambiguous_source_bars_rejected(mutation, message):
    bars, prepared = _simulation()
    if mutation == 'duplicate': bars.insert(1, dict(bars[0]))
    if mutation == 'out_of_order': bars[1], bars[2] = bars[2], bars[1]
    if mutation == 'off_tick': bars[1]['close'] = 101.24
    if mutation == 'bad_ohlc': bars[1]['low'] = 200.
    if mutation == 'nan': bars[1]['volume'] = float('nan')
    if mutation == 'bad_grid': bars[1]['decision_time_utc'] = '2026-09-02T00:06:00+00:00'
    if mutation == 'nq': bars[1]['contract'] = 'NQZ26'
    with pytest.raises(ValueError, match=message):
        replay_strategy(bars, prepared)


def test_session_boundary_cancels_pending_even_if_segment_wrong():
    bars, prepared = _simulation()
    for b in bars[2:]: b['session_date'] = '2026-09-03'
    result = replay_strategy(bars, prepared, family='TREND')
    assert result['blockers']['pending_expired_or_gap'] == 1


def test_marked_daily_loss_limit_pauses_before_e0_soft_boundary():
    bars, prepared = _simulation()
    bars[3].update(open=1., high=1., low=1., close=1.)
    result = replay_strategy(bars, prepared, family='TREND')
    assert result['risk_state'] == 'PAUSED'
    assert result['blockers']['session_one_percent_loss_pause'] == 1
    assert result['mdd_fraction'] >= .01
    assert result['mdd_basis'].endswith('NOT_INTRABAR')


def test_same_path_cost_stress_does_not_delete_losing_or_small_trades():
    bars, prepared = _simulation()
    result = replay_strategy(bars, prepared, family='TREND')
    stress = _same_path_cost_stress([result])['multiples']
    assert stress['1']['trade_count'] == stress['2']['trade_count'] == stress['4']['trade_count']
    assert stress['1']['net_pnl_usd'] > stress['2']['net_pnl_usd'] > stress['4']['net_pnl_usd']


@pytest.mark.parametrize('sign,entry,exit_price,expected', [
    (1, 100.25, 109.75, 17.),
    (-1, 99.75, 90.25, 17.),
    (-1, 99.75, 110.25, -23.),
    (1, 101., 109., 8.),
    (-1, 99., 91., 8.),
])
def test_signed_mnq_pnl_and_commission_both_sides(sign, entry, exit_price, expected):
    cost_multiple = 4 if (entry, exit_price) in ((101., 109.), (99., 91.)) else 1
    assert directional_net_pnl(entry, exit_price, sign, 1, cost_multiple) == pytest.approx(expected)
    assert directional_net_pnl(entry, exit_price, sign, 2, cost_multiple) == pytest.approx(expected * 2)


def test_short_stop_is_loss_not_profitable_due_to_direction_bug():
    bars, prepared = _simulation()
    for entries in prepared.values():
        for c in entries:
            c['side'] = 'SHORT'
            c['technical_signal'] = {'level': 102.}
    # An adverse short stop is hit on the opening trade bar, together with TP.
    # Short stops must be losses; pre-v2 research incorrectly omitted sign.
    bars[2].update(high=120., low=90.)
    result = replay_strategy(bars, prepared, family='TREND')
    assert result['trade_count'] >= 1
    trade = result['trades'][0]
    assert trade['side'] == 'SHORT'
    assert trade['reason'] == 'HARD_STOP_STOP_FIRST'
    assert trade['net_pnl_usd'] < 0
    assert result['execution_permitted'] is False and result['approved'] is False


def test_malformed_pnl_direction_fails_closed():
    with pytest.raises(ValueError, match='DIRECTION_SIGN'):
        directional_net_pnl(100., 99., 0, 1, 1)
    with pytest.raises(ValueError, match='POSITIVE_INTEGER'):
        directional_net_pnl(100., 99., -1, 0, 1)
