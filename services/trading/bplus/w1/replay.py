"""Actual saved R1 -> data contract -> forecasts -> existing B+ -> Fake replay.

Historical bars and model snapshots remain retrospective; this is not a source
receipt replay or forward experiment. Missing NQ/news/macro remain missing.
"""
import argparse
from collections import Counter
from dataclasses import asdict
from datetime import timedelta
import gzip
import hashlib
import json
from pathlib import Path
from time import perf_counter
import pandas as pd
from .models import _study, forecast_set, strategy_candidates, validate_study
from .data import retrospective_snapshot, market_event_from_bar
from .contracts import timestamp
from .runtime import W1Runtime
from ..market import Frame
from ..validation import content_hash
from ...core import Bar


def percentiles(values):
    if not values:return {'p50':None,'p95':None,'p99':None,'max':None,'count':0,'over_45_seconds':0}
    values=sorted(values)
    def q(p):
        i=(len(values)-1)*p;lo=int(i);hi=min(lo+1,len(values)-1)
        return values[lo]+(values[hi]-values[lo])*(i-lo)
    return dict(p50=q(.5),p95=q(.95),p99=q(.99),max=max(values),count=len(values),
                over_45_seconds=sum(x>45 for x in values))


def run(study_path, archive_path, out, *, limit=None, runtime_factory=None, on_progress=None):
    study_path,archive_path,out=map(Path,(study_path,archive_path,out))
    if out.exists() and any(out.iterdir()):raise ValueError('W1_NEW_REPLAY_OUTPUT_REQUIRED')
    out.mkdir(parents=True,exist_ok=True)
    study=_study(str(study_path.resolve()));source=validate_study(study_path)
    bars_file=archive_path/'mnq_5m.csv.gz'
    price_hash=hashlib.sha256(bars_file.read_bytes()).hexdigest()
    if price_hash!=study['plan']['source_bars_sha256']:raise ValueError('W1_PRICE_INPUT_HASH')
    table=pd.read_csv(bars_file).sort_values('decision_time_utc')
    # CSV blanks in source/publication metadata are missing, never IEEE NaN
    # timestamps or an invented receipt. Invalid missing OHLC still fails A QA.
    bars=table.astype(object).where(pd.notna(table),None).to_dict('records')
    folds={t:i for i,f in enumerate(study['plan']['folds']) for t in f['eval_times']}
    plan=dict(version='w1.actual_replay.v1',role='RETROSPECTIVE',source=source,
              price_sha256=price_hash,eval_rows_planned=len(folds),limit=limit,
              registry=[],historical_receipt_verified=False,
              virtual_clock_lease_seconds=60*86400,
              lease_note='Long lease for sparse historical virtual clock only; live/QA expiry tested separately.',
              source_receipt_latency_measurable=False,execution_permitted=False)
    plan['plan_hash']=content_hash(plan)
    (out/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
    first=min(folds,key=timestamp)
    runtime=(runtime_factory or W1Runtime)(out/'RETROSPECTIVE.sqlite3',role='RETROSPECTIVE',owner='W1-REAL-ARCHIVE',
                      now=first,registry=(),lease_seconds=60*86400)
    history=[];previous=None;segment=None;count=0;forecast_count=0;candidate_count=0
    processing=[];inference=[];runtime_times=[];blockers=Counter();family_counts=Counter()
    core_hash=hashlib.sha256();forecast_hash=hashlib.sha256()
    target=out/'decisions.jsonl.gz'
    with gzip.open(target,'wt') as log:
        for bar in bars:
            at=bar['decision_time_utc']
            if (previous is None or segment!=bar['segment_id'] or
                timestamp(at)-timestamp(previous)!=timedelta(minutes=5)):
                history=[]
            history.append(bar);history=history[-60:]
            previous,segment=at,bar['segment_id']
            if at not in folds:continue
            if limit is not None and count>=limit:break
            if on_progress:
                on_progress({'phase':'BEFORE_EVENT','completed':count,'decision_time_utc':at})
            started=perf_counter();row=study['index'][at]
            # Future targets remain inside the frozen archive validator only;
            # not passed to candidate generation, runtime, or the feature envelope.
            observation={k:row[k] for k in ('contract','decision_time_utc','features')}
            feature=retrospective_snapshot(observation,study['plan']['source_data_hash'])
            analyzed={}
            def analyze():
                begin=perf_counter();fs=forecast_set(observation,folds[at],study_path)
                inference.append(perf_counter()-begin)
                candidates=strategy_candidates(observation,fs,history)
                analyzed.update(fs=fs,candidates=candidates)
                return {'forecasts':fs,'candidates':candidates}
            event=market_event_from_bar(bar,'RETROSPECTIVE',price_hash,interval_minutes=5,
                                        source_id='R1_ORIGINAL_MNQ_5M_ARCHIVE')
            actual=tuple(Bar(timestamp(b['decision_time_utc']),*(b[k] for k in ('open','high','low','close','volume'))) for b in history)
            # Honest actual single-contract frame. This cannot pass the existing
            # verified NQ-continuous/roll/PIT gate. No fake bridge or layers.
            frames={'5m':Frame('5m',actual,at,'MNQ_SINGLE_CONTRACT_RETROSPECTIVE',price_hash,True,False)}
            result=runtime.process(event,frames=frames,analysis_factory=analyze)
            fs,candidates=analyzed['fs'],analyzed['candidates']
            decision=result['decision']
            if decision is None or decision['side']!='FLAT' or decision['quantity']!=0:
                raise AssertionError('W1_REAL_APPROVAL_BYPASS')
            if result['fills_count'] or runtime.broker.snapshot()['orders']:
                raise AssertionError('W1_REAL_FAKE_FILL_OR_INTENT')
            if len(decision['selection']['rejected'])!=len(candidates):
                raise AssertionError('W1_MODEL_CANDIDATES_NOT_CONNECTED_TO_EXISTING_SELECTOR')
            blockers.update(decision['blockers'])
            for c in candidates:family_counts[c['family']]+=1
            core={'at':at,'fold':folds[at],'feature_envelope_hash':feature['envelope_hash'],
                  'forecast_set_hash':fs['forecast_set_hash'],'candidate_hash':content_hash(candidates),
                  'risk_decision_hash':result['risk_decision']['envelope_hash'],
                  'decision_id':decision['decision_id'],'side':decision['side'],'quantity':decision['quantity'],
                  'rejected':decision['selection']['rejected'],'blockers':decision['blockers'],
                  'fills_count':result['fills_count'],'execution_permitted':False}
            core_hash.update((json.dumps(core,sort_keys=True,separators=(',',':'))+'\n').encode())
            forecast_hash.update((fs['forecast_set_hash']+'\n').encode())
            elapsed=perf_counter()-started;processing.append(elapsed)
            runtime_times.append(result['timing']['processing_seconds'])
            log.write(json.dumps(core|{'benchmark_processing_seconds':elapsed},sort_keys=True)+'\n')
            count+=1;forecast_count+=len(fs['forecasts']);candidate_count+=len(candidates)
            if on_progress:
                on_progress({'phase':'AFTER_EVENT','completed':count,'decision_time_utc':at,
                             'decision':decision,'forecast_set_hash':fs['forecast_set_hash'],
                             'candidate_hash':content_hash(candidates)})
    snap=runtime.status()['snapshot']
    report=dict(version='w1.actual_replay.report.v1',role='RETROSPECTIVE',source=source,
        status='ENGINEERING_PASS_RESEARCH_ONLY',plan_hash=plan['plan_hash'],actual_archive_rows_processed=count,
        saved_model_forecasts=forecast_count,same_target_ensemble_forecasts=3*count,
        strategy_candidates_evaluated=candidate_count,candidate_families=dict(family_counts),
        no_trade_decisions=count,fake_order_intents=len(snap['orders']),fake_fills=len(snap['fills']),
        core_result_hash=core_hash.hexdigest(),forecast_trajectory_hash=forecast_hash.hexdigest(),
        current_blockers=dict(blockers),timing_seconds={'data_inference_strategy_runtime':percentiles(processing),
          'model_inference':percentiles(inference),'runtime':percentiles(runtime_times)},
        latency_scope='LOCAL_REPLAY_COMPUTATION_BENCHMARK_NOT_LIVE_BAR_CLOSE_TO_RECEIPT_LATENCY',
        historical_receipt_latency=None,live_45_second_sla_verified=False,
        real_forward_observations=0,real_forward_predictions=0,matured_forward_outcomes=0,
        genuine_nq_minute_rows=0,actual_news_records=0,independent_final_rows=0,
        approved_models=0,external_account_requests=0,execution_permitted=False)
    report['report_hash']=content_hash(report)
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def main():
    p=argparse.ArgumentParser();p.add_argument('--study',type=Path,required=True)
    p.add_argument('--archive',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--limit',type=int);a=p.parse_args()
    print(json.dumps(run(a.study,a.archive,a.out,limit=a.limit),indent=2))


if __name__=='__main__':main()

