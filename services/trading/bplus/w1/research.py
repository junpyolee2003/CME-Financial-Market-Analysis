"""Frozen, saved-model strategy experiments on exposed development WFO only.

No fitting, registry writes, broker clients, account access or independent-test
claims. The next-open OHLC simulation is distinct from the B+ runtime NO_TRADE
path: it deliberately studies unapproved hypotheses without submitting orders.
"""
import argparse
import gzip
import hashlib
import json
import math
import re
from collections import Counter
from datetime import timedelta
from pathlib import Path
from statistics import mean, stdev
import pandas as pd
from .models import _study, forecast_set, strategy_candidates, validate_study, FAMILIES, KINDS
from .contracts import timestamp
from ..quant.core_ml.portable import core_digest
from ..quant.core_ml.learning import CoreConfig
from ..quant.r1.research import measure, aggregate
from ..policy import size_contracts
from ..risk import AccountRisk
from ..signals import observe, ConfirmationPolicy
from ..quant.retrospective.shadow import risk_params
from ...core import Bar

VERSION = 'w1.development.strategy.study.v2.signed_pnl'
CONFIRM = {'TREND': 2, 'BREAKOUT': 3, 'PULLBACK': 2, 'MEAN_REVERSION': 1}


def metrics(trades, *, mdd=0., ending_equity=100000., counters=None):
    pnl = [t['net_pnl_usd'] for t in trades]
    n = len(pnl)
    tail = sorted(pnl)[:max(1, math.ceil(.05 * n))] if n else []
    se = stdev(pnl) / math.sqrt(n) if n > 1 else None
    # This normal approximation is only a development sensitivity diagnostic;
    # serial dependence/selection prevents calling it a validated strategy LCB.
    lcb = mean(pnl) - 1.96 * se if se is not None else None
    return {'trade_count': n, 'net_pnl_usd': sum(pnl), 'ending_equity_usd': ending_equity,
            'mdd_fraction': mdd, 'cvar95_loss_usd': max(0., -mean(tail)) if tail else None,
            'mean_trade_net_usd': mean(pnl) if pnl else None,
            'development_iid_approximation_lcb95_usd': lcb,
            'lcb_is_validated': False, 'independent_event_count': None,
            'turnover_contracts': sum(2 * t['quantity'] for t in trades),
            'stop_count': sum('STOP' in t['reason'] for t in trades),
            'blockers': dict(counters or {}), 'execution_permitted': False}


def directional_net_pnl(entry_price, exit_price, sign, quantity, cost_multiple):
    """MNQ USD ($2/point/contract), with execution slippage in fill prices.

    sign=+1 LONG, -1 SHORT. Each commission side costs $1 * multiple;
    entry/exit prices have already paid their directional tick slippage.
    This is retrospective research math, never an execution authorization.
    """
    if type(sign) is not int or sign not in (-1, 1):
        raise ValueError('W1_DIRECTION_SIGN_REQUIRED')
    if type(quantity) is not int or quantity < 1 or cost_multiple not in (1, 2, 4):
        raise ValueError('W1_POSITIVE_INTEGER_QUANTITY_AND_COST_POLICY_REQUIRED')
    return sign * (exit_price - entry_price) * 2 * quantity - 2 * cost_multiple * quantity


def replay_strategy(bars, prepared, *, family='PORTFOLIO', cost_multiple=1,
                    risk_policy='FIXED', start=None, end=None, initial_equity=100000.):
    """One position, causal close signals, later next-open entry, stop-first.

    `prepared` is a timestamp -> research candidate list produced without labels.
    Hypothesis research bypasses *approval* only inside this standalone simulator;
    shared sizing and E0 risk state are still authoritative and cannot be bypassed.
    """
    if family not in (*FAMILIES, 'PORTFOLIO', 'NO_TRADE') or cost_multiple not in (1, 2, 4) or risk_policy not in ('FIXED', 'NONINCREASING'):
        raise ValueError('W1_FROZEN_RESEARCH_POLICY_REQUIRED')
    rows = bars.to_dict('records') if hasattr(bars, 'to_dict') else list(bars)
    if not rows:
        raise ValueError('W1_RESEARCH_BARS_REQUIRED')
    previous_time = None
    for b in rows:
        now = timestamp(b['decision_time_utc'])
        if now.minute % 5 or now.second or now.microsecond:
            raise ValueError('W1_COMPLETED_5M_GRID_REQUIRED')
        if previous_time is not None and now <= previous_time:
            raise ValueError('W1_ORDERED_UNIQUE_BARS_REQUIRED')
        previous_time = now
        if not re.fullmatch(r'MNQ[HMUZ]\d{2}', b.get('contract', '')):
            raise ValueError('W1_MNQ_MONTH_ONLY')
        values = [b.get(k) for k in ('open', 'high', 'low', 'close', 'volume')]
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in values):
            raise ValueError('W1_FINITE_OHLCV_REQUIRED')
        o, h, l, c, v = values
        if min(o, h, l, c) <= 0 or h < max(o, c) or l > min(o, c) or h < l or v < 0 or int(v) != v:
            raise ValueError('W1_VALID_OHLCV_REQUIRED')
        if any(abs(p/.25-round(p/.25)) > 1e-8 for p in (o, h, l, c)):
            raise ValueError('W1_MNQ_QUARTER_TICK_REQUIRED')
    start = timestamp(start or rows[0]['decision_time_utc'])
    end = timestamp(end or rows[-1]['decision_time_utc'])
    rows = [b for b in rows if start <= timestamp(b['decision_time_utc']) <= end]
    risk = AccountRisk(initial_equity)
    cash = initial_equity
    peak = cash
    mdd = 0.
    position = None
    pending = None
    previous = None
    states = {}
    consumed = set()
    trades = []
    counters = Counter()
    daily = {}
    daily_paused = set()
    last_exit = None
    dynamic_fraction = .001

    def finish(price, at, reason):
        nonlocal cash, position, last_exit, states, peak, mdd
        sign = position['sign']
        exit_price = price - sign * .25 * cost_multiple
        pnl = directional_net_pnl(position['entry'], exit_price, sign, position['quantity'], cost_multiple)
        cash += pnl
        peak = max(peak, cash)
        mdd = max(mdd, 1-cash/peak)
        trade = {k: position[k] for k in ('family', 'quantity', 'entry', 'entry_at', 'entry_decision_at',
                                          'stop', 'target', 'setup_id', 'signal_id', 'risk_fraction', 'regime', 'quality')}
        trade.update(exit=exit_price, exit_at=at, side='LONG' if sign > 0 else 'SHORT',
                     net_pnl_usd=pnl, reason=reason)
        trades.append(trade)
        risk.closed(reason)
        risk.mark(cash)
        last_exit = timestamp(at)
        position = None
        # Later independent technical setup required. This is not a claim of
        # full C+ macro/news/NQ reanalysis, which is unavailable in the archive.
        states = {}

    def protect(b, gap=False):
        if position is None:
            return
        sign = position['sign']
        at = b['decision_time_utc']
        if (sign > 0 and b['open'] <= position['stop']) or (sign < 0 and b['open'] >= position['stop']):
            finish(b['open'], at, 'GAP_HARD_STOP')
        elif (sign > 0 and b['open'] >= position['target']) or (sign < 0 and b['open'] <= position['target']):
            finish(position['target'], at, 'GAP_TARGET_CONSERVATIVE')
        elif gap:
            finish(b['open'], at, 'DATA_GAP_EXIT')
        elif (sign > 0 and b['low'] <= position['stop']) or (sign < 0 and b['high'] >= position['stop']):
            finish(position['stop'], at, 'HARD_STOP_STOP_FIRST')
        elif (sign > 0 and b['high'] >= position['target']) or (sign < 0 and b['low'] <= position['target']):
            finish(position['target'], at, 'HARD_TAKE_PROFIT')
        elif timestamp(at) >= position['expires']:
            finish(b['close'], at, 'PREDECLARED_15M_TIME_EXIT')

    for b in rows:
        at = b['decision_time_utc']
        now = timestamp(at)
        gap = previous is None or b['segment_id'] != previous['segment_id'] or now - timestamp(previous['decision_time_utc']) != timedelta(minutes=5) or b['contract'] != previous['contract'] or b['session_date'] != previous['session_date']
        day = b['session_date']
        daily.setdefault(day, cash)
        if gap:
            counters['gap_or_roll_boundaries'] += 1
            states = {}
        protect(b, gap)
        if pending:
            if not position and not gap and now == pending['decision_at'] + timedelta(minutes=5):
                c = pending['candidate']
                fraction = .001
                if risk_policy == 'NONINCREASING':
                    # D13 research policy can only reduce the preregistered
                    # base budget. It cannot use realized future returns.
                    if c['research_interval_envelope_half_width_usd'] > max(c['research_expected_net_usd_one_contract'], 0.):
                        dynamic_fraction = min(dynamic_fraction, .0005)
                    if risk.state not in ('NORMAL', 'REDUCED'):
                        dynamic_fraction = 0.
                    fraction = dynamic_fraction
                params = risk_params(cash, c['atr'], state=risk.state, risk_fraction=fraction)
                params.update(initial_equity=initial_equity,
                              session_start_equity=daily[day], session_pnl=cash-daily[day],
                              stop_points=c['stop_points'], target_points=c['target_points'],
                              commission_side=float(cost_multiple), slippage_ticks_side=float(cost_multiple))
                size = size_contracts(params)
                if size['quantity']:
                    sign = 1 if c['side'] == 'LONG' else -1
                    entry = b['open'] + sign * .25 * cost_multiple
                    position = {'family': c['family'], 'sign': sign, 'quantity': size['quantity'], 'entry': entry,
                                'entry_at': (now-timedelta(minutes=5)).isoformat(),
                                'entry_decision_at': pending['decision_at'].isoformat(),
                                'stop': entry-sign*c['stop_points'], 'target': entry+sign*c['target_points'],
                                'expires': pending['decision_at']+timedelta(minutes=15),
                                'setup_id': c['setup_id'], 'signal_id': pending['signal_id'],
                                'risk_fraction': fraction, 'regime': c.get('regime', 'UNKNOWN'),
                                'quality': c.get('quality', 'UNKNOWN')}
                    protect(b)
                else:
                    counters.update(size['blockers'])
            else:
                counters['pending_expired_or_gap'] += 1
            pending = None
        mark = cash + ((b['close']-position['entry'])*2*position['quantity']*position['sign'] if position else 0.)
        risk.mark(mark)
        peak = max(peak, mark)
        mdd = max(mdd, 1-mark/peak)
        if mark <= daily[day]*.99:
            if day not in daily_paused:
                counters['session_one_percent_loss_pause'] += 1
                daily_paused.add(day)
            if risk.state in ('NORMAL', 'REDUCED'):
                risk.state = 'PAUSED'
        if position and risk.state in ('SOFT_PAUSE', 'HARD_LOCKOUT', 'PAUSED'):
            finish(b['close'], at, 'E0_' + risk.state)
        if position or pending or family == 'NO_TRADE' or risk.state not in ('NORMAL', 'REDUCED'):
            previous = b
            continue
        if last_exit is not None and now <= last_exit:
            counters['same_bar_reentry_blocked'] += 1
            previous = b
            continue
        eligible = []
        for c in prepared.get(at, []):
            fam = c['family']
            if fam == 'EVENT' or (family != 'PORTFOLIO' and fam != family):
                continue
            if c['research_expected_net_usd_one_contract'] is None or c['research_expected_net_usd_one_contract'] <= 3*(cost_multiple-1):
                counters['nonpositive_cost_stressed_forecast'] += 1
                continue
            state = states.get(fam)
            if state and state['side'] != c['side']:
                state = None
            if not state and not c['signal_valid']:
                continue
            if c['forecast']['out_of_distribution']:
                counters['model_ood'] += 1
                continue
            if state:
                setup, level = state['setup_id'], state['level']
            else:
                setup, level = c['setup_id'], c['technical_signal']['level']
            bar = Bar(now, b['open'], b['high'], b['low'], b['close'], b['volume'])
            policy = ConfirmationPolicy('w1.fixed.'+fam, CONFIRM[fam], 1, .1, 15)
            state = observe(state, bar, level, c['side'], c['atr'], policy, setup,
                            available_at_utc=at, decision_time_utc=now)
            if state['status'] in ('WATCH', 'INVALIDATED'):
                states.pop(fam, None)
            elif state['status'] == 'CONFIRMED':
                states.pop(fam, None)
                if state['signal_id'] not in consumed:
                    eligible.append((c['research_utility_usd'], fam, {**c, 'setup_id': setup}, state['signal_id']))
            else:
                states[fam] = state
        if eligible:
            eligible.sort(key=lambda x: (-x[0], x[1]))
            _, _, c, signal = eligible[0]
            consumed.add(signal)
            pending = {'candidate': c, 'signal_id': signal, 'decision_at': now}
        previous = b
    if position:
        finish(rows[-1]['close'], rows[-1]['decision_time_utc'], 'END_OF_FOLD_RESEARCH_EXIT')
    result = metrics(trades, mdd=mdd, ending_equity=cash, counters=counters)
    result.update(family=family, cost_multiple=cost_multiple, risk_policy=risk_policy,
                  risk_state=risk.state, trades=trades, stop_first=True,
                  one_position_max=True, pending_at_end_discarded=pending is not None,
                  confirmed_bars_by_family=CONFIRM, fixed_initial_equity=initial_equity,
                  mdd_basis='BAR_CLOSE_AND_REALIZED_WITH_FEES_NOT_INTRABAR',
                  session_loss_limit_fraction=.01,
                  full_cplus_verified=False, source_pit_certified=False,
                  retrospective_research_only=True, approved=False)
    return result


def _aggregate(blocks):
    trades = [t for b in blocks for t in b['trades']]
    result = metrics(trades, mdd=max((b['mdd_fraction'] for b in blocks), default=0.),
                     ending_equity=100000.+sum(b['net_pnl_usd'] for b in blocks))
    result['losing_folds'] = sum(b['net_pnl_usd'] < 0 for b in blocks)
    result['folds'] = len(blocks)
    # Fold capital resets are explicit; this is not one uninterrupted account.
    result['equity_basis'] = 'SUM_OF_SEPARATE_100K_FOLD_EXPERIMENTS'
    result['stability'] = {'regime': {}, 'quality': {}}
    for group in ('regime', 'quality'):
        for value in sorted({t[group] for t in trades}):
            subset = [t for t in trades if t[group] == value]
            result['stability'][group][value] = metrics(subset)
    return result


def _same_path_cost_stress(blocks):
    """Hold the 1x signals/quantities/fills fixed; charge extra all-in costs.

    Separate from the 2x/4x simulator reruns, where eligibility and safe integer
    sizing react to the declared higher cost. No favorable trade deletion here.
    """
    stress = {}
    for multiple in (1, 2, 4):
        adjusted = []
        for block in blocks:
            cash = peak = 100000.
            drawdown = 0.
            trades = []
            for t in block['trades']:
                t = dict(t)
                t['net_pnl_usd'] -= (multiple-1)*3.*t['quantity']
                trades.append(t)
                cash += t['net_pnl_usd']
                peak = max(peak, cash)
                drawdown = max(drawdown, 1-cash/peak)
            adjusted.append({'trades': trades, 'net_pnl_usd': cash-100000.,
                             'mdd_fraction': drawdown})
        stress[str(multiple)] = _aggregate(adjusted)
    return {'method': 'FIX_1X_TRADES_QUANTITIES_EXTRA_3_USD_PER_CONTRACT_PER_COST_MULTIPLE',
            'mdd_basis': 'CLOSED_TRADE_EQUITY_ONLY_NOT_INTRABAR', 'multiples': stress}


def run(study_path, archive_path, out):
    study_path, archive_path, out = map(Path, (study_path, archive_path, out))
    s = _study(str(study_path.resolve()))
    validated = validate_study(study_path)
    bars_path = archive_path/'mnq_5m.csv.gz'
    bars = pd.read_csv(bars_path).sort_values('decision_time_utc')
    if hashlib.sha256(bars_path.read_bytes()).hexdigest() != s['plan']['source_bars_sha256']:
        raise ValueError('W1_R1_PRICE_SOURCE_HASH_MISMATCH')
    out.mkdir(parents=True, exist_ok=True)
    if (out/'plan.json').exists():
        raise ValueError('W1_PLAN_ALREADY_FROZEN_USE_NEW_OUTPUT_DIRECTORY')
    plan = {'version': VERSION, 'scope': 'EXPLORATORY_RETROSPECTIVE',
            'source_plan_hash': s['plan']['plan_hash'], 'source_report_hash': s['report']['report_hash'],
            'source_data_hash': s['plan']['data_hash'], 'source_bars_sha256': s['plan']['source_bars_sha256'],
            'folds': s['plan']['folds'], 'horizons': [5, 15, 60], 'learners': list(KINDS),
            'forecast_policy': 'FOUR_FAMILY_SAME_TARGET_EQUAL_MEAN_15M_PAYOFF',
            'strategy_families': [*FAMILIES, 'NO_TRADE', 'PORTFOLIO'],
            'confirmation_bars': CONFIRM, 'cost_multiples': [1, 2, 4],
            'cost_sensitivity': ['RESIMULATE_ELIGIBILITY_AND_SAFE_SIZING',
                                 'SAME_1X_PATH_FIXED_TRADES_AND_QUANTITIES'],
            'risk_policies': ['FIXED', 'NONINCREASING'], 'risk_base': .001,
            'dynamic_risk': 'CEILING_ONLY_0.001_TO_0.0005_TO_0_NEVER_UP',
            'session_margin_fee_rules': 'RESEARCH_ASSUMPTIONS_NOT_ENTITLEMENT_CERTIFICATION',
            'selection_tuning_or_training': False, 'independent_forward_rows': 0,
            'old_966_used': False, 'all_evaluation_previously_exposed': True,
            'actual_news_rows': 0, 'actual_nq_continuous_rows': 0,
            'event_strategy': 'UNAVAILABLE', 'execution_permitted': False}
    plan['plan_hash'] = core_digest(plan)
    (out/'plan.json').write_text(json.dumps(plan, indent=2)+'\n')
    # Plan write precedes every forecast and every new strategy evaluation.
    predictions = {}
    prepared_by_fold = {}
    all_candidates = []
    for i, fold in enumerate(s['plan']['folds']):
        prepared = {}
        eval_times = set(fold['eval_times'])
        history = []
        segment = None
        previous = None
        forecast_hashes = []
        for b in bars[bars.decision_time_utc <= fold['eval_end']].to_dict('records'):
            at = b['decision_time_utc']
            if previous is None or b['segment_id'] != segment or timestamp(at)-timestamp(previous) != timedelta(minutes=5):
                history = []
            history.append(b)
            history = history[-60:]
            segment, previous = b['segment_id'], at
            if at not in eval_times:
                continue
            row = s['index'][at]
            fs = forecast_set(row, i, study_path)
            forecast_hashes.append(fs['forecast_set_hash'])
            for key, pred in fs['forecasts'].items():
                predictions.setdefault(key, {}).setdefault(i, {})[at] = pred
            for h, pred in fs['ensembles'].items():
                predictions.setdefault(h+':ensemble', {}).setdefault(i, {})[at] = pred
            candidates = strategy_candidates(row, fs, history)
            for c in candidates:
                c['atr'] = row['features']['values'].get('5m.atr14')
                slope = row['features']['values'].get('5m.ma20_slope_atr')
                vol = row['features']['values'].get('5m.realized_vol20')
                c['regime'] = ('TREND_UP' if slope and slope > 0 else 'TREND_DOWN') + ('_HIGH_VOL' if vol and vol > .001 else '_LOW_VOL')
                c['quality'] = 'CLEAN21' if row['clean21'] else 'BROAD_OTHER'
            prepared[at] = candidates
            all_candidates.append({'fold': i, 'at': at, 'forecast_hash': fs['forecast_set_hash'],
                                   'candidate_hash': core_digest(candidates),
                                   'technical_families': [c['family'] for c in candidates if c['signal_valid']]})
        if len(prepared) != len(fold['eval_times']):
            raise ValueError('W1_EVALUATION_BAR_COVERAGE_MISMATCH')
        prepared_by_fold[i] = prepared
        print(json.dumps({'fold': i, 'forecasts': len(prepared), 'forecast_hash': core_digest(forecast_hashes)}), flush=True)
    c = CoreConfig(**s['plan']['config'])
    reproduction = []
    for h in (5, 15, 60):
        for kind in (*KINDS, 'ensemble'):
            blocks = []
            for i, fold in enumerate(s['plan']['folds']):
                b = s['bundles'][(i, h, 'ridge' if kind == 'ensemble' else kind)]
                valid = [s['index'][t] for t in fold['eval_times']]
                blocks.append(measure(b, valid, c, predictions[f'{h}:{kind}'][i]))
            summary = aggregate(blocks)
            reference = next(x for x in (s['report']['ensembles'] if kind == 'ensemble' else s['report']['comparisons'])
                             if x['key'] == (f'{h}:EQUAL_MEAN_SAME_TARGET' if kind == 'ensemble' else f'{h}:CFA8:{kind}'))
            if summary != reference['summary']:
                raise ValueError('W1_SAVED_MODEL_REPRODUCTION_MISMATCH:'+str((h, kind)))
            reproduction.append({'horizon': h, 'kind': kind, 'summary': summary, 'exact_r1_summary_match': True})
    experiments = []
    for family in (*FAMILIES, 'NO_TRADE', 'PORTFOLIO'):
        if family == 'EVENT':
            experiments.append({'family': family, 'status': 'UNAVAILABLE_NO_ACTUAL_NEWS_HISTORY', 'trade_count': 0, 'execution_permitted': False})
            continue
        for policy in ('FIXED', 'NONINCREASING'):
            for cost in (1, 2, 4):
                blocks = [replay_strategy(bars, prepared_by_fold[i], family=family, risk_policy=policy,
                                         cost_multiple=cost, start=fold['eval_start'], end=fold['eval_end'])
                          for i, fold in enumerate(s['plan']['folds'])]
                experiment = {'family': family, 'risk_policy': policy, 'cost_multiple': cost,
                              'summary': _aggregate(blocks), 'blocks': blocks}
                if cost == 1:
                    experiment['same_path_cost_stress'] = _same_path_cost_stress(blocks)
                experiments.append(experiment)
    report = {'version': VERSION, 'scope': 'EXPLORATORY_RETROSPECTIVE',
              'status': 'INSUFFICIENT_EVIDENCE', 'plan_hash': plan['plan_hash'],
              'models': validated, 'saved_model_reproduction': reproduction,
              'evaluation_rows_per_model': sum(len(f['eval_times']) for f in s['plan']['folds']),
              'strategy_experiments': experiments,
              'candidate_trajectory_hash': core_digest(all_candidates),
              'actual_refits': 0, 'new_independent_holdout_rows': 0,
              'old_966_used': False, 'forward_rows_used': 0,
              'approved_models': 0, 'approved_strategies': 0,
              'operating_selection': 'NO_TRADE', 'execution_permitted': False,
              'limitations': ['ALREADY_EXPOSED_DEVELOPMENT_WFO', 'SOURCE_NOT_PIT_CERTIFIED',
                             'RESEARCH_FEE_MARGIN_AND_BAR_FILL_ASSUMPTIONS',
                             'NO_REAL_NEWS_OR_NQ_CONTINUOUS', 'NO_FULL_CPLUS_OR_G5_APPROVAL',
                             'ENSEMBLE_PROBABILITY_NOT_SEPARATELY_CALIBRATED',
                             'LCB_NORMAL_APPROXIMATION_NOT_DEPENDENCE_ADJUSTED']}
    report['report_hash'] = core_digest(report)
    (out/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    with gzip.open(out/'candidate_trajectory.jsonl.gz', 'wt') as f:
        for row in all_candidates:
            f.write(json.dumps(row, sort_keys=True)+'\n')
    print(json.dumps({'report_hash': report['report_hash'], 'experiments': len(experiments), 'approved_strategies': 0}), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--study', type=Path, required=True)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    a = parser.parse_args()
    run(a.study, a.archive, a.out)


if __name__ == '__main__':
    main()
