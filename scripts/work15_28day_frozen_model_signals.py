"""Replay original frozen Work13/14 predictors on a real 28-day historical window.

Research only; emits candidate decisions for later account-aware simulator.
No training, model mutation, order submission or live account access.
"""
import argparse,json
from pathlib import Path
import pandas as pd
import numpy as np
from scripts.work15_work12_source_preflight import audit
from services.trading.bplus.work13.data import prepare
from services.trading.bplus.work14.research import prepare as prepare14
from services.trading.bplus.work15.inference import FrozenModels
ROOT=Path(__file__).resolve().parents[1]
from services.trading.bplus.work12.pipeline import FOLDS

def fold_for_window(start,end):
    matches=[tag for tag,a,b in FOLDS if start>=pd.Timestamp(a,tz='UTC') and end<=pd.Timestamp(b,tz='UTC')]
    if len(matches)!=1:raise ValueError('28DAY_WINDOW_OUTSIDE_SINGLE_TRAINED_TEST_FOLD')
    return matches[0]

def run(assets,out,start,days=28,features_root=None):
    if days!=28:raise ValueError('FOUR_WEEK_WINDOW_REQUIRED')
    dest=Path(out).expanduser().resolve()
    if dest==ROOT or ROOT in dest.parents:raise ValueError('OUTPUT_OUTSIDE_REPO_REQUIRED')
    if (dest/'model_signal_matrix.csv').exists():raise FileExistsError('REFUSE_OVERWRITE')
    pre=audit(ROOT)
    if pre['status']!='SOURCE_READY':raise ValueError('ORIGINAL_MARKET_SOURCE_REQUIRED')
    frozen=FrozenModels(assets)
    start=pd.Timestamp(start,tz='UTC')
    end=start+pd.Timedelta(days=28)
    fold=fold_for_window(start,end)
    dest.mkdir(parents=True,exist_ok=True)
    if features_root:
        external=Path(features_root).expanduser().resolve()
        if not (external/'cache/focused.pkl').is_file() or not (external/'cache/minute.pkl').is_file():
            raise FileNotFoundError('COMPLETE_SHARED_FEATURE_CACHE_REQUIRED')
        (dest/'features').symlink_to(external,target_is_directory=True)
        print('REUSING_EXISTING_SHARED_FEATURE_CACHE',str(external),flush=True)
    else:
        print('WORK13_FEATURE_PREPARATION_START',flush=True)
        m,d,x=prepare(ROOT/'data/work12',ROOT,dest/'features')
    # Both Work13 and Work14 fitted on completed 15-minute, warm rows.
    # Focused Work14 frame restores safe_first_/safe_vintage_ PIT columns.
    focused=dest/'features/cache/focused.pkl'
    if not focused.is_file():
        print('WORK14_SAFE_MACRO_FEATURE_PREPARATION_START',flush=True)
        prepare14(ROOT/'data/work12',ROOT,dest/'features')
    x=pd.read_pickle(focused)
    subset=x[(x.index>=start)&(x.index<end)].copy()
    if len(subset)<100:raise ValueError('INSUFFICIENT_28DAY_FEATURES')
    if 'daily_available_at' not in subset:raise ValueError('DAILY_AVAILABILITY_COLUMN_MISSING')
    if subset.index.min()<start or subset.index.max()>=end:raise ValueError('WINDOW_LEAK')
    print('FROZEN_MODEL_INFERENCE_START',len(frozen.cases),len(subset),flush=True)
    rows=[];failures=[]
    for j,(case_id,case) in enumerate(sorted(frozen.cases.items())):
        try:
            # Use each fold's historically trained model; never apply future-fold weights.
            if case.get('fold')!=fold:continue
            predictions=frozen.predict(case_id,subset)
            from services.trading.bplus.work13.pipeline import score_signals
            from services.trading.bplus.work14.research import make_signal
            frame=subset.copy();frame.attrs['vol_cut']=case.get('vol_cut',0.)
            signals=(score_signals(predictions,case['task'],case['gate'],frame,case['horizon'])
               if case['work']=='work13' else make_signal(predictions,frame,case['horizon'],case['task'],case['effective_variant'],case['gate']))
            active=signals[signals.side!=0]
            for t,z in active.iterrows():
                rows.append({'at_utc':t.isoformat(),'case_id':case_id,'work':case['work'],
                  'fold':case['fold'],'side':int(z.side),'stop_points':float(z.stop),
                  'target_points':float(z.target),'horizon_minutes':int(z.minutes)})
        except Exception as exc:
            failures.append({'case_id':case_id,'error':type(exc).__name__+':'+str(exc)[:160]})
        if (j+1)%40==0:print('MODEL_CASES_PROCESSED',j+1,flush=True)
    if failures:
        report={'status':'INCOMPLETE_MODEL_CASES','failed_cases':len(failures),
                'failures':failures,'window_start':str(start),'window_end':str(end),
                'backtest_executed':False,'execution_permitted':False}
        (dest/'signal_matrix_report.json').write_text(json.dumps(report,indent=2))
        return report
    if not rows:
        report={'status':'NO_REPLAYABLE_SIGNALS','cases_total':len(frozen.cases),'failures':failures[:25],
                'window_start':str(start),'window_end':str(end),'execution_permitted':False}
        (dest/'signal_matrix_report.json').write_text(json.dumps(report,indent=2))
        return report
    signals=pd.DataFrame(rows).sort_values(['at_utc','case_id'])
    signals.to_csv(dest/'model_signal_matrix.csv',index=False)
    report={'status':'WORK13_WORK14_28DAY_SIGNALS_EXPORTED','window_start':str(start),
        'window_end':str(end),'initial_equity_usd_for_followup':100000,
        'original_frozen_models':True,'retrained':False,'fold_used':fold,'case_count_total':len(frozen.cases),
        'case_count_signaling':int(signals.case_id.nunique()),
        'signal_rows':len(signals),'work_signal_counts':signals.work.value_counts().to_dict(),
        'failed_cases':len(failures),'failures_preview':failures[:20],
        'backtest_executed':False,'dynamic_sizing_executed':False,'execution_permitted':False,
        'warnings':['HISTORICAL_RESEARCH_FOLDS_NOT_INDEPENDENT_APPROVAL','SIGNALS_ONLY_NOT_TRADING_PNL',
                    'ARCHIVE_NEWS_AND_MACRO_AVAILABILITY_NOT_BROKER_PIT',
                    'CONTINUOUS_NQ_ROLL_UNVERIFIED']}
    (dest/'signal_matrix_report.json').write_text(json.dumps(report,indent=2))
    return report
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--assets',required=True)
    p.add_argument('--out',required=True);p.add_argument('--start',default='2025-07-07')
    p.add_argument('--features-root',default=None)
    a=p.parse_args()
    print(json.dumps(run(a.assets,a.out,a.start,features_root=a.features_root),indent=2))
