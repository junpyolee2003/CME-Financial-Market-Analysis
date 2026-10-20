"""Non-mutating Work13/14 integrated 4-week replay prerequisites.

Does not place orders, train models, or claim a backtest was run.
"""
import argparse,json,os
from pathlib import Path
from services.trading.bplus.work12.data import AXIS_PATHS
from scripts.work15_work12_source_preflight import audit
ROOT=Path(__file__).resolve().parents[1]
def run(assets=None):
    pre=audit(ROOT)
    data=ROOT/'data/work12'
    known=[ROOT/'data/work12',ROOT/'data/work13',ROOT/'data/work14']
    modeldirs=[Path(assets).expanduser().resolve()] if assets else []
    modeldirs += [Path.home()/'MNQ_Work15_Artifacts/assets',ROOT/'data/runtime/competition2026/work15_models',ROOT/'data/work15/models',ROOT/'data/work13/models',ROOT/'data/work14/models']
    models=[]
    for folder in modeldirs:
        if (folder/'manifest.json').is_file() and (folder/'cases.json').is_file():
            models.append({'path':str(folder),'kind':'FROZEN_WORK15_ASSETS'})
        elif folder.is_dir() and list(folder.rglob('*.joblib')):
            models.append({'path':str(folder),'kind':'JOBLIB_RESEARCH_MODELS'})
    newsdir=data/'news/history'
    files=list(newsdir.rglob('*')) if newsdir.is_dir() else []
    news=sum(p.is_file() for p in files)
    macro=sum((ROOT/p).is_file() for p in AXIS_PATHS)
    code_present=all((ROOT/p).is_file() for p in ('services/trading/bplus/work13/pipeline.py','services/trading/bplus/work14/research.py','services/trading/bplus/work15/inference.py'))
    full=bool(models) and news>0 and macro>0 and pre.get('status')=='SOURCE_READY' and code_present
    return {'status':'READY_TO_BUILD_INTEGRATED_REPLAY' if full else 'INPUTS_MISSING_FOR_FULL_WORK13_WORK14_REPLAY',
        'initial_equity_usd':100000,'window_days':28,'four_week_fresh_reset':True,
        'model_artifacts_found':models,'news_archive_file_count':news,
        'macro_source_present':macro,'macro_source_expected':len(AXIS_PATHS),
        'market_source_status':pre.get('status'),
        'backtest_executed':False,'execution_permitted':False,'model_candidates_approved':0,
        'note':'Existing Work14 CSV reports are not a 28-day dynamic-size integrated backtest.'}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--assets',default=None)
    a=p.parse_args();print(json.dumps(run(a.assets),indent=2))
