"""Offline candidate research. Purged expanding folds and untouched final holdout.

Research scores NEVER approve a release or open a broker connection. Synthetic
or auxiliary data exercises the implementation but cannot validate MNQ profit.
"""
from dataclasses import asdict, replace
from math import sqrt
from statistics import mean, pstdev
from .backtest import BacktestConfig, run_backtest
from .core import Bar, Signal, StrategyConfig, _atr, _ema, generate_signal
from .data import DatasetIdentity, audit_bars, asof_macro

CANDIDATES = ('baseline_breakout', 'ema_trend', 'mean_reversion', 'volatility_breakout',
              'ridge', 'logistic', 'hist_gradient_boosting')


def rule_signal(bars, config=StrategyConfig(), name='baseline_breakout'):
    if name == 'baseline_breakout':
        return generate_signal(bars, config)
    if name == 'volatility_breakout':
        return generate_signal(bars, replace(config, breakout_bars=10, stop_atr=2.0, target_atr=4.0))
    base = generate_signal(bars, config)
    if base.reason in ('NO_BARS', 'UNSORTED_OR_DUPLICATED_BARS', 'INCOMPLETE_RECENT_FIVE_MINUTE_HISTORY',
                       'INSUFFICIENT_HISTORY', 'FIVE_MINUTE_CLOSE_TIME_REQUIRED', 'INSUFFICIENT_COMPLETED_HTF_BARS', 'ZERO_ATR'):
        return base
    closes = [b.close for b in bars]
    atr = _atr(bars,14)
    fast, slow = _ema(closes,20), _ema(closes,60)
    if name == 'ema_trend':
        side = 'LONG' if fast>slow and closes[-1]>fast else 'SHORT' if fast<slow and closes[-1]<fast else 'FLAT'
    elif name == 'mean_reversion':
        deviation = pstdev(closes[-20:])
        z = (closes[-1]-mean(closes[-20:]))/deviation if deviation else 0
        # Avoid a strong trend; this is a research hypothesis, not a guarantee.
        side = 'SHORT' if z>2 and abs(fast-slow)<atr else 'LONG' if z < -2 and abs(fast-slow)<atr else 'FLAT'
    else:
        raise ValueError('UNKNOWN_RULE_CANDIDATE')
    return Signal(side,bars[-1].close_time,'CANDIDATE_'+name.upper(),atr,1.5*atr,3*atr)


def causal_features(bars, macro_values=None):
    """All features end at the supplied completed close. No revised backfill."""
    if len(bars)<61:
        raise ValueError('INSUFFICIENT_FEATURE_HISTORY')
    closes=[b.close for b in bars]
    scale=max(_atr(bars,14),0.25)
    result=[(closes[-1]-closes[-1-lag])/scale for lag in (1,3,12)]
    result += [(_ema(closes,20)-_ema(closes,60))/scale,
               (closes[-1]-mean(closes[-20:]))/max(pstdev(closes[-20:]),0.25),
               (bars[-1].high-bars[-1].low)/scale]
    return result+[float(v) for _,v in sorted((macro_values or {}).items())]


def train_predictor(bars, train_end, candidate, macro=None, horizon=3, cost_points=1.5):
    """Labels stop BEFORE train_end, which is before validation/holdout."""
    import numpy as np
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.linear_model import Ridge, LogisticRegression
    from sklearn.ensemble import HistGradientBoostingRegressor
    observations = macro or []
    names = sorted({o.name for o in observations if o.pit_verified})
    def features(history):
        values=asof_macro(observations,history[-1].close_time)
        if any(n not in values for n in names):
            return None
        return causal_features(history,{n:values[n] for n in names})
    xs, ys = [], []
    for i in range(210,train_end-horizon):
        history=bars[max(0,i-749):i+1]
        # Labels with an intervening market gap are excluded.
        if any(b.close_time-a.close_time != __import__('datetime').timedelta(minutes=5)
               for a,b in zip(bars[i:i+horizon],bars[i+1:i+horizon+1])):
            continue
        x=features(history)
        if x is not None:
            xs.append(x);ys.append(bars[i+horizon].close-bars[i].close)
    if len(xs)<100:
        return lambda b,c: Signal('FLAT',b[-1].close_time,'INSUFFICIENT_TRAINING_DATA')
    if candidate=='logistic':
        if len(set(y>0 for y in ys))<2:
            return lambda b,c: Signal('FLAT',b[-1].close_time,'SINGLE_CLASS_TRAINING')
        estimator=make_pipeline(StandardScaler(),LogisticRegression(C=0.1,max_iter=300,random_state=0))
        estimator.fit(np.asarray(xs),np.asarray(ys)>0)
        magnitude=mean(abs(y) for y in ys)
    else:
        estimator=(HistGradientBoostingRegressor(max_iter=60,max_leaf_nodes=7,l2_regularization=10,random_state=0)
                   if candidate=='hist_gradient_boosting' else make_pipeline(StandardScaler(),Ridge(alpha=100)))
        estimator.fit(np.asarray(xs),np.asarray(ys))
    def predict(history, config):
        base=generate_signal(history,config)
        if base.reason in ('NO_BARS','UNSORTED_OR_DUPLICATED_BARS','INCOMPLETE_RECENT_FIVE_MINUTE_HISTORY',
                           'INSUFFICIENT_HISTORY','FIVE_MINUTE_CLOSE_TIME_REQUIRED','INSUFFICIENT_COMPLETED_HTF_BARS','ZERO_ATR'):
            return base
        x=features(history)
        if x is None:
            return Signal('FLAT',history[-1].close_time,'MACRO_PIT_UNAVAILABLE')
        expected=((2*float(estimator.predict_proba([x])[0][1])-1)*magnitude
                  if candidate=='logistic' else float(estimator.predict([x])[0]))
        side='LONG' if expected>cost_points else 'SHORT' if expected < -cost_points else 'FLAT'
        atr=_atr(history,14)
        return Signal(side,history[-1].close_time,'ML_CANDIDATE_'+candidate.upper(),atr,1.5*atr,3*atr)
    return predict


def walk_forward_splits(n, train=750, validation=250, purge=3):
    holdout_start=int(n*0.8)
    if holdout_start-train < validation or n-holdout_start<250:
        raise ValueError('INSUFFICIENT_WALK_FORWARD_HISTORY')
    splits=[]
    start=train
    while start+validation<=holdout_start:
        splits.append((start-purge,start,start+validation))
        start+=validation
    return splits,holdout_start


def _score(result):
    return {k:v for k,v in result.items() if k not in ('trades','equity_curve','model_limitations')}


def research_candidates(bars, identity: DatasetIdentity, macro=None, names=CANDIDATES):
    if identity.interval_minutes!=5:
        raise ValueError('FIVE_MINUTE_RESEARCH_REQUIRED')
    audit=audit_bars(bars,identity)
    if audit['status']!='AUDITED':
        raise ValueError('INVALID_RESEARCH_DATA')
    splits,holdout=walk_forward_splits(len(bars))
    results=[]
    config=BacktestConfig()
    trials=[(False,[])]+([(True,macro)] if macro else [])
    for macro_enabled, observations in trials:
        for name in names:
            if name not in CANDIDATES:
                raise ValueError('UNKNOWN_CANDIDATE')
            folds=[]
            def fit(end, costs=config):
                fn=(train_predictor(bars,end,name,observations,cost_points=costs.commission_per_side_usd+costs.slippage_ticks_per_side*0.5)
                    if name in ('ridge','logistic','hist_gradient_boosting')
                    else lambda b,c: rule_signal(b,c,name))
                if macro_enabled and name not in ('ridge','logistic','hist_gradient_boosting'):
                    original=fn
                    def gated(b,c):
                        values=asof_macro(observations,b[-1].close_time)
                        # Prespecified risk hypothesis, identical causal joins for all rules.
                        if not values or values.get('VIX',100)>=30:
                            return Signal('FLAT',b[-1].close_time,'MACRO_RISK_FILTER')
                        return original(b,c)
                    fn=gated
                return fn
            for train_end,start,end in splits:
                result=run_backtest(bars[:end],config,signal_fn=fit(train_end),evaluation_start=start)
                folds.append({'train_end_exclusive':train_end,'validation_start':start,'validation_end_exclusive':end,'metrics':_score(result)})
            net=sum(f['metrics']['net_pnl_usd'] for f in folds)
            count=sum(f['metrics']['trade_count'] for f in folds)
            robust=(net>0 and count>=30 and all(f['metrics']['net_pnl_usd']>0 and f['metrics']['trade_count']>=10
                                               and f['metrics']['max_drawdown_fraction']<=0.01 for f in folds))
            results.append({'candidate':name,'macro_enabled':macro_enabled,'folds':folds,
                            'validation_net_pnl_usd':net,'validation_trade_count':count,'validation_gate_passed':robust,
                            'revision':name+'-v1','research_only':True,'approved_release':False})
    eligible=[r for r in results if r['validation_gate_passed']]
    baseline=next((r for r in results if r['candidate']=='baseline_breakout' and not r['macro_enabled']),None)
    # Extra complexity must beat the baseline on the SAME folds/costs.
    eligible=[r for r in eligible if r is baseline or not baseline or r['validation_net_pnl_usd']>baseline['validation_net_pnl_usd']]
    winner=max(eligible,key=lambda r:r['validation_net_pnl_usd'],default=None)
    final=None
    sensitivity=[]
    if winner:
        name=winner['candidate'];observations=macro if winner['macro_enabled'] else []
        for ticks in (1,2,4):
            costs=replace(config,slippage_ticks_per_side=ticks)
            fn=(train_predictor(bars,holdout-3,name,observations,cost_points=costs.commission_per_side_usd+ticks*0.5)
                if name in ('ridge','logistic','hist_gradient_boosting') else lambda b,c: rule_signal(b,c,name))
            if winner['macro_enabled'] and name not in ('ridge','logistic','hist_gradient_boosting'):
                original=fn
                def gated(b,c):
                    values=asof_macro(observations,b[-1].close_time)
                    if not values or values.get('VIX',100)>=30:
                        return Signal('FLAT',b[-1].close_time,'MACRO_RISK_FILTER')
                    return original(b,c)
                fn=gated
            # Selection remains frozen before touching the final holdout.
            result=run_backtest(bars,costs,signal_fn=fn,evaluation_start=holdout)
            sensitivity.append({'slippage_ticks_per_side':ticks,'metrics':_score(result)})
        final=sensitivity[0]['metrics']
    actual=audit['actual_mnq']
    status=('PASSED_OOS' if actual and winner and final and final['net_pnl_usd']>0
            and final['trade_count']>=10 and all(s['metrics']['net_pnl_usd']>0 for s in sensitivity) else 'NOT_VALIDATED' if not actual else 'FAILED_OOS')
    return {'report_version':'1.0.0','data_audit':audit,'cost_assumptions':asdict(config),'candidates':results,
            'selected_research_candidate':winner['candidate'] if winner else None,'holdout_start':holdout,
            'holdout_metrics':final,'cost_sensitivity':sensitivity,'backtest_status':status,'approved_release':False,
            'runtime_selection':'NO_TRADE','trial_count':len(results),
            'limitations':['FIXED_SMALL_CANDIDATE_SET_NO_STATISTICAL_MULTIPLE_TESTING_CLAIM',
                           'NO_FORMAL_PARAMETER_STABILITY_OR_REGIME_STRATIFIED_SIGNIFICANCE_YET',
                           'NEW_DATA_REVISION_REQUIRED_FOR_ANOTHER_FINAL_HOLDOUT_EVALUATION',
                           'PART6_PART7_5D_10D_FORECASTS_NOT_INTRADAY_LABELS']}


from .selection import select_strategy
