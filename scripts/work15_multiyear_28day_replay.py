"""All consecutive full 28-day windows in historical frozen-model folds.

Reuses a prepared read-only feature cache; skips no-signal windows, does not
train, fit, deploy, approve models or place orders.
"""
import argparse,subprocess,sys,json
from pathlib import Path
import pandas as pd
from services.trading.bplus.work12.pipeline import FOLDS

def all_windows():
    starts=[]
    for tag,a,b in FOLDS:
        cur=pd.Timestamp(a)+pd.offsets.Week(weekday=0)
        if cur.date()==pd.Timestamp(a).date():cur=pd.Timestamp(a)
        while cur+pd.Timedelta(days=28)<=pd.Timestamp(b):
            starts.append(str(cur.date()))
            cur+=pd.Timedelta(days=28)
    return starts

DATES=all_windows()

def main(assets,features_root,out,margin):
    root=Path(out).expanduser().resolve()
    if (root/'multiwindow_summary.json').exists():
        raise FileExistsError('REFUSE_TO_OVERWRITE_FINISHED_STUDY')
    features=Path(features_root).expanduser().resolve()
    if not (features/'cache/focused.pkl').exists():raise FileNotFoundError('SHARED_FOCUSED_FEATURES_REQUIRED')
    daily=pd.read_pickle(features/'cache/daily.pkl')
    market=pd.read_pickle(features/'cache/minute.pkl')
    print('DATA_RANGE_DAILY',str(daily.index.min()),str(daily.index.max()),len(daily),flush=True)
    print('DATA_RANGE_MINUTE',str(market.index.min()),str(market.index.max()),len(market),flush=True)
    root.mkdir(parents=True,exist_ok=True)
    records=[]
    for date in DATES:
        target=root/date
        signals=target/'signals'
        result=target/'account'
        if not (signals/'signal_matrix_report.json').is_file():
            cmd=[sys.executable,'-m','scripts.work15_28day_frozen_model_signals','--assets',str(assets),
                '--features-root',str(features),'--start',date,'--out',str(signals)]
            subprocess.run(cmd,check=True)
        sr=json.loads((signals/'signal_matrix_report.json').read_text())
        if sr['status']=='WORK13_WORK14_28DAY_SIGNALS_EXPORTED':
            if not (result/'summary.json').exists():
                cmd=[sys.executable,'-m','scripts.work15_28day_aggressive_sensitivity',
                     '--signals',str(signals),'--margin',str(margin),'--out',str(result)]
                subprocess.run(cmd,check=True)
            cases=pd.read_csv(result/'comparison.csv')
            c4=cases[cases.cost_multiplier==4]
            records.extend(dict(window_start=date,**r) for r in c4.to_dict('records'))
        elif sr['status']=='NO_REPLAYABLE_SIGNALS':
            print('WINDOW_NO_SIGNALS',date,flush=True)
        else:raise RuntimeError(f'FAILED_MODEL_REPLAY {date}: {sr["status"]}')
    if records:
        allresults=pd.DataFrame(records)
        allresults.to_csv(root/'all_window_cost4.csv',index=False)
        elig=allresults[allresults.weekly_2plus_pass==True]
        top=elig.sort_values('net_usd',ascending=False).head(15)
        outcome={'status':'MULTI_YEAR_28DAY_WINDOW_RESEARCH_COMPLETE',
          'windows_requested':len(DATES),'scenario_rows_cost4':len(allresults),
          'weekly_frequency_pass_rows':len(elig),
          'eligible_leaders':top[['window_start','case_id','profile','trades','weekly_trades','net_usd','max_drawdown_pct']].to_dict('records'),
          'date_ranges':{'daily':[str(daily.index.min()),str(daily.index.max())],
                         'minute':[str(market.index.min()),str(market.index.max())]},
          'execution_permitted':False,'approved':False,
          'limitations':['PRETRAINED WFO FOLDS START 2023H2; 2022 MINUTE USED FOR TRAINING CONTEXT, NOT PRETRAINED 2022 TEST FOLD',
                         'OLDER DAILY DATA USED IN HISTORICAL FEATURE CONTEXT, NOT INTRADAY SIMULATED EXECUTION',
                         'NONOVERLAPPING 28-DAY WINDOWS, NOT ALL OVERLAPPING ROLLING START DATES',
                         'SINGLE WINDOW POSITIVE RETURN DOES NOT CONSTITUTE INDEPENDENT VALIDATION']}
    else:outcome={'status':'NO_WINDOW_SIGNALS','windows_requested':len(DATES),'approved':False}
    (root/'multiwindow_summary.json').write_text(json.dumps(outcome,indent=2,default=str))
    print(json.dumps(outcome,indent=2,default=str))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--assets',required=True);p.add_argument('--features-root',required=True)
    p.add_argument('--out',required=True);p.add_argument('--margin',type=float,default=4637.)
    a=p.parse_args();main(a.assets,a.features_root,a.out,a.margin)
