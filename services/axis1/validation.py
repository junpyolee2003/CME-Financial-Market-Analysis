"""Reproducible daily NQ auxiliary-price study, separate from frozen Parts 6/7.

No strategy simulation, transaction prices, trading returns or probabilities.
ALFRED first-release values enter only on the UTC day AFTER realtime_start.
Current-final macro histories are excluded from this candidate's predictors.
"""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[2]
HORIZON = 5
SERIES = ('UNRATE', 'ICSA', 'CPILFESL', 'PCEPILFE')


def released_feature(frame, *, yoy=False):
    f = frame.copy()
    f['date'] = pd.to_datetime(f['date'], errors='coerce')
    f['realtime_start'] = pd.to_datetime(f['realtime_start'], errors='coerce')
    f['value'] = pd.to_numeric(f['value'], errors='coerce')
    f = f.dropna().sort_values(['realtime_start', 'date'])
    f = f.loc[f['realtime_start'] >= f['date']]
    # Construct each statistic ONLY from observations already published then.
    # Exact observation-month lookup avoids year-on-year row-offset leakage.
    known, rows = {}, []
    for release, batch in f.groupby('realtime_start', sort=True):
        for r in batch.itertuples():
            if np.isfinite(r.value):
                known[r.date] = r.value
        latest = max(known)
        value = known[latest]
        if yoy:
            prior = latest - pd.DateOffset(years=1)
            value = (value / known[prior] - 1) if prior in known and known[prior] > 0 else np.nan
        rows.append({'available_at': release + pd.Timedelta(days=1), 'observed_at': latest, 'value': value})
    return pd.DataFrame(rows)


def panel(root=ROOT):
    source = root / 'data/raw/yfinance/NQ_F_continuous_aux.csv'
    p = pd.read_csv(source, encoding='utf-8-sig')
    p['date'] = pd.to_datetime(p['date']).dt.tz_localize(None)
    p = p.sort_values('date').drop_duplicates('date')
    close = pd.to_numeric(p['Close'], errors='coerce')
    p['momentum_5'] = close.pct_change(5, fill_method=None).shift(2)
    p['momentum_20'] = close.pct_change(20, fill_method=None).shift(2)
    p['volatility_20'] = close.pct_change(fill_method=None).rolling(20).std().shift(2)
    p['target'] = close.shift(-HORIZON) / close - 1
    p['target_end'] = p['date'].shift(-HORIZON)
    inputs = [source]
    for key in SERIES:
        file = root / f'data/raw/alfred/{key}_first_release.csv'
        inputs.append(file)
        r = released_feature(pd.read_csv(file, encoding='utf-8-sig'), yoy=key in ('CPILFESL', 'PCEPILFE'))
        # stale first releases do not survive an arbitrary historical forward-fill.
        r[key] = r['value']
        r = r.rename(columns={'observed_at': key + '_observed', 'available_at': key + '_available'})
        p = pd.merge_asof(p.sort_values('date'), r[[key+'_available', key+'_observed', key]].sort_values(key+'_available'),
                          left_on='date', right_on=key+'_available', direction='backward')
        maximum = 21 if key == 'ICSA' else 75
        p.loc[(p['date'] - p[key+'_observed']).dt.days > maximum, key] = np.nan
        if key == 'ICSA':
            p[key] = np.log(p[key].where(p[key] > 0))
    features = ['momentum_5', 'momentum_20', 'volatility_20', *SERIES]
    result = p.replace([np.inf, -np.inf], np.nan).dropna(subset=features+['target', 'target_end'])
    return result, features, inputs


def metrics(y, pred):
    return {'mse': float(np.mean((y-pred)**2)), 'mae': float(np.mean(np.abs(y-pred))), 'n': len(y)}


def fit(train, features, alpha):
    return make_pipeline(StandardScaler(), Ridge(alpha=alpha)).fit(train[features], train['target'])


def evaluate(root=ROOT):
    p, features, inputs = panel(root)
    p = p.loc[p['date'] >= '2010-01-01']
    folds, alpha_scores = [], {}
    # Hyperparameters are selected on 2015..2022 ONLY. Each annual fold purges
    # training outcomes which were not observable by its first test timestamp.
    for alpha in (1., 100., 10000.):
        records = []
        for year in range(2015, 2023):
            start, end = pd.Timestamp(year,1,1), pd.Timestamp(year+1,1,1)
            train = p.loc[p['target_end'] < start]
            test = p.loc[(p['date'] >= start) & (p['target_end'] < end)]
            if len(train) < 500 or len(test) < 100:
                continue
            y = test['target'].to_numpy()
            pred = fit(train, features, alpha).predict(test[features])
            baseline = metrics(y, np.full(len(y), train['target'].mean()))
            candidate = metrics(y, pred)
            records.append({'year':year, 'alpha':alpha,'train_n':len(train),'train_last_label':str(train['target_end'].max().date()),
                            'test_first':str(test['date'].min().date()),'candidate':candidate,'expanding_mean':baseline,
                            'improved':candidate['mse'] < baseline['mse']})
        alpha_scores[alpha] = sum(r['candidate']['mse']*r['candidate']['n'] for r in records)/sum(r['candidate']['n'] for r in records)
        folds += records
    alpha = min(alpha_scores, key=alpha_scores.get)
    start, end = pd.Timestamp('2023-01-01'), pd.Timestamp('2026-01-01')
    train = p.loc[p['target_end'] < start]
    test = p.loc[(p['date'] >= start) & (p['target_end'] < end)]
    m = fit(train, features, alpha)
    y = test['target'].to_numpy()
    candidate = metrics(y,m.predict(test[features]))
    mean = metrics(y,np.full(len(y),train['target'].mean()))
    zero = metrics(y,np.zeros(len(y)))
    selected = [r for r in folds if r['alpha'] == alpha]
    improved = candidate['mse'] < .99 * min(mean['mse'],zero['mse']) and sum(r['improved'] for r in selected) >= 6
    scal, ridge = m.steps[0][1],m.steps[1][1]
    result = {'schema_version':'1.0','model_id':'nq_daily_release_candidate_v1','adopted':False,
              'evaluation_kind':'AUXILIARY_PRICE_FORECAST_ERROR_NOT_TRADING_PERFORMANCE',
              'baseline_improvement_gate':bool(improved),'selected_alpha':alpha,'features':features,
              'walk_forward':folds,'holdout':{'start':str(test['date'].min().date()),'end':str(test['date'].max().date()),
              'candidate':candidate,'expanding_mean':mean,'zero_return':zero},
              'rejection_reasons':['NO_ENTITLED_CME_CONTRACT_HISTORY','EXACT_INTRADAY_RELEASE_CLOCK_UNAVAILABLE'] + ([] if improved else ['NO_ROBUST_BASELINE_IMPROVEMENT']),
              'input_sha256':{str(f.relative_to(root)):hashlib.sha256(f.read_bytes()).hexdigest() for f in inputs},
              'first_release_policy':'FIRST_RELEASE_ONLY_NO_LATER_REVISION_HISTORY; realtime_start +1 UTC DAY',
              'technical_policy':'Yahoo daily features lagged two rows; labels are five-session auxiliary close changes',
              'training_end':str(train['target_end'].max().date()),'full_input_end':str(p['date'].max().date()),
              'research_parameters_only':{'mean':scal.mean_.tolist(),'scale':scal.scale_.tolist(),'coef':ridge.coef_.tolist(),'intercept':float(ridge.intercept_)},
              'limitations':['Date-level availability only; original ingestion timestamps unavailable.',
                'First-release CPI/PCE base-year comparability and Yahoo rolls can distort returns.',
                'Overlapping five-day labels; fold errors are not independent significance tests.',
                '2026 observations excluded from selection and holdout; no claim of real-time shadow validation.',
                'No spread, slippage, costs, leverage, contract volume or strategy P&L evaluated.'],
              'forecast_probability':None,'execution_permitted':False}
    return result


if __name__ == '__main__':
    out = ROOT / 'analysis/operational/nq_v1/validation.json'
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(evaluate(),ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    print(out)
