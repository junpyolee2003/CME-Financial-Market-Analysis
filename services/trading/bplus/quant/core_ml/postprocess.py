"""Fixed 15m technical-family development OHLC replay, not strategy approval."""
import argparse,json,gzip
from pathlib import Path
import pandas as pd
from .learning import fit,CoreConfig
from .portable import core_predict,core_digest
from .integration import shadow,cycle
from .exposure import assert_unexposed
from ..retrospective.shadow import ohlc_replay
from ...broker import BPlusFakeBroker
from ...engine import BPlusEngine
from ...qa import fixture_inputs
from ..contract import timestamp
import tempfile

def main():
    p=argparse.ArgumentParser();p.add_argument('--archive',type=Path,required=True);p.add_argument('--study',type=Path,required=True);a=p.parse_args()
    plan=json.loads((a.study/'plan.json').read_text());c=CoreConfig(**plan['config'])
    with gzip.open(a.archive/'research_rows.jsonl.gz','rt') as f:rows=[json.loads(x) for x in f]
    index={r['decision_time_utc']:r for r in rows};dictionary=json.loads((a.archive/'feature_dictionary.json').read_text())
    names=sorted(n for n,d in dictionary.items() if d['group']=='technical')
    bars=pd.read_csv(a.archive/'mnq_5m.csv.gz');results={}
    for kind in ('ridge','logistic','lightgbm','xgboost'):
        blocks=[]
        for i,f in enumerate(plan['folds']):
            train=[index[t] for t in f['train_times']];valid=[index[t] for t in f['eval_times']];assert_unexposed(train+valid)
            b=json.loads((a.study/'fold_models'/('15_TECHNICAL_'+kind)/(str(i)+'.json')).read_text())
            subset=bars[bars.decision_time_utc<=f['eval_end']]
            replay=ohlc_replay(b,valid,subset,f['eval_start'],c,predictor=core_predict);blocks.append(replay)
        results[kind]=dict(blocks=blocks,trades=sum(x['trade_count'] for x in blocks),net_usd=sum(x['net_pnl_usd'] for x in blocks))
        print(kind,results[kind]['trades'],results[kind]['net_usd'],flush=True)
    # Real research bundle + real snapshot goes to existing exact Fake engine.
    b=json.loads((a.study/'models/15_TECHNICAL_lightgbm.json').read_text());r=rows[-1]
    setups=[dict(family=s,side='LONG',setup_id='research-new-'+s,stop_points=10,news_available=False) for s in ('TREND','BREAKOUT','PULLBACK','MEAN_REVERSION','EVENT')]
    valuation=shadow(b,r['features'],{'mnq_price':r['labels']['5']['entry_price'],'contract':'MNQZ26','regime':'UNKNOWN'},setups)
    with tempfile.TemporaryDirectory() as temp:
        now=timestamp(r['decision_time_utc']);fake=BPlusFakeBroker(Path(temp)/'fake.sqlite3',now=now,lease_seconds=3600)
        # Fixture context is explicitly synthetic; model and numeric snapshot real.
        frames,layers,bridge=fixture_inputs(now)
        integration=cycle(BPlusEngine(fake,[],fixture=True),now,frames,layers,bridge,bundle=b,feature_snapshot=r['features'],setups=setups,regime='TREND')
        assert integration['quantity']==0 and not fake.snapshot()['fills'] and integration['core_ml_shadow']['quantity']==0
        integration=dict(side=integration['side'],quantity=0,model_hash=b['model_hash'],shadow=integration['core_ml_shadow'],
            context_scope='SYNTHETIC_ENGINE_CONTEXT_WITH_REAL_ARCHIVE_NUMERIC_SNAPSHOT',fake_fills=0,execution_permitted=False)
    result=dict(scope='DEVELOPMENT_OHLC_NOT_G5_NOT_UNSEEN_OOS',predeclared_family='15m TECHNICAL all four learners',results=results,
        valuations=valuation,fake_integration=integration,external_account_calls=0,execution_permitted=False)
    result['result_hash']=core_digest(result);(a.study/'offline_integration.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
