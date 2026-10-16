"""Offline actual MNQ + archived Axis1 research importer/ML runner. No accounts."""
from pathlib import Path
import argparse,json,gzip,hashlib
from dataclasses import asdict
from .importer import read_sqlite,sha
from .sources import load_sources
from .features import make_rows
from .study import run_comparison,ResearchConfig
from ...validation import HoldoutLedger,content_hash
from ...news_bridge.gold import read_jsonl,UPSTREAM
from ..contract import DICTIONARY


def write_json(path,obj):path.write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n')
def write_gzip(path,data):path.write_bytes(gzip.compress(data,mtime=0))

def build(db,root,release,*,news_jsonl=None):
    minute,frames,sessions,quarantine,quality=read_sqlite(db)
    records,dictionary,inventory,original=load_sources(root,release)
    archive=read_jsonl(news_jsonl) if news_jsonl else None
    if archive:
        for name in ('editorial_importance','editorial_confidence'):
            dictionary['retrospective.news.'+name]={'group':'news','unit':'editorial_rating_not_probability','max_age_seconds':86400,'version':'gold.bridge.v1'}
    rows,coverage=make_rows(frames[5],frames[15],records,dictionary,news_provider=(lambda at:archive.at(at)[0]) if archive else None)
    return {'minute':minute,'frames':frames,'sessions':sessions,'quarantine':quarantine,'quality':quality,'rows':rows,'coverage':coverage,
            'dictionary':dictionary,'inventory':inventory,'original_eligibility':original,'news':archive.status() if archive else {
                'status':'UNAVAILABLE_NO_AUTHORIZED_NEWSITEM_EXPORT','input_rows':0,'live_connected':False,'database_connected':False,'external_alerts_sent':0,'upstream_commit':UPSTREAM,
                'manual_gold_links_excluded':6,'reason':'Gold snapshot has six manual message links but lacks exact publication/receipt/body hashes/classification history'}}

def run(db,root,release,out,*,news_jsonl=None,config=ResearchConfig(),prepare_only=False,resume_postprocessing=False):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    built=build(db,root,release,news_jsonl=news_jsonl);rows=built['rows'];partitions={'BROAD':rows,'CLEAN21':[r for r in rows if r['clean21']]}
    # Rebuild against the same immutable inputs before fitting; no repeated holdout search.
    second=build(db,root,release,news_jsonl=news_jsonl)
    if content_hash(second['rows'])!=content_hash(rows):raise ValueError('DATASET_TWO_RUN_REPLAY_MISMATCH')
    manifest={**built['quality'],'feature_dictionary':built['dictionary'],'source_matrix':built['inventory'],
              'coverage':built['coverage'],'news':built['news'],'partition_rows':{k:len(v) for k,v in partitions.items()},
              'rows_sha256':content_hash(rows),'two_run_raw_to_feature_reproducibility':'PASS',
              'row_contract':'ACTUAL_MNQ_SINGLE_CONTRACT_EXPLORATORY_RETROSPECTIVE_NOT_NQ_CONTINUOUS',
              'core_feature_contract_count':len(DICTIONARY),'input_receipt_is_backfill':True}
    write_json(out/'data_manifest.json',manifest);write_json(out/'quarantine.json',built['quarantine']);write_json(out/'source_matrix.json',built['inventory'])
    write_json(out/'source_eligibility_101.json',built['original_eligibility']);write_json(out/'feature_dictionary.json',built['dictionary'])
    write_json(out/'feature_coverage.json',built['coverage']);write_json(out/'news_bridge_status.json',built['news'])
    for name,frame in [('mnq_1m',built['minute']),('mnq_5m',built['frames'][5]),('mnq_15m',built['frames'][15]),('sessions',built['sessions'])]:
        write_gzip(out/(name+'.csv.gz'),frame.to_csv(index=False,float_format='%.12g',lineterminator='\n').encode())
    write_gzip(out/'research_rows.jsonl.gz',('\n'.join(json.dumps(r,sort_keys=True,separators=(',',':'),allow_nan=False) for r in rows)+'\n').encode())
    if prepare_only:return manifest
    if resume_postprocessing:
        report=json.loads((out/'study_report.json').read_text());models=json.loads((out/'research_models.json').read_text())
        expected_data_hash=content_hash({k:content_hash(v) for k,v in partitions.items()})
        if content_hash({k:v for k,v in report.items() if k!='report_hash'})!=report['report_hash'] or report['data_hash']!=expected_data_hash or report['plan']['config']!=json.loads(json.dumps(asdict(config))):raise ValueError('FROZEN_REPLAY_PLAN_OR_DATA_MISMATCH')
        if any(content_hash({k:v for k,v in b.items() if k!='model_hash'})!=b['model_hash'] for b in models.values()):raise ValueError('FROZEN_REPLAY_MODEL_MISMATCH')
    else:
        report,models=run_comparison(partitions,dictionary=built['dictionary'],manifest=manifest,ledger=HoldoutLedger(out/'holdout.sqlite3'),config=config)
    write_json(out/'study_report.json',report);write_json(out/'research_models.json',models)
    from .shadow import shadow_candidate,ohlc_replay
    key=next(c['key'] for c in report['comparisons'] if c['partition']=='BROAD' and c['horizon']==15 and c['ablation']=='TECHNICAL' and c['kind']=='ridge')
    last=rows[-1];snapshot=shadow_candidate(models[key],last['features'],{'equity':100000.,'mnq_price':last['labels']['15']['entry_price'],'account_state':'NORMAL'})
    replay=ohlc_replay(models[key],rows,built['frames'][5],report['plan']['holdout_start'],config)
    write_json(out/'shadow.json',snapshot);write_json(out/'ohlc_replay.json',replay)
    # One frozen final model/input repeated without retraining or changing holdout choices.
    assert snapshot==shadow_candidate(models[key],last['features'],{'equity':100000.,'mnq_price':last['labels']['15']['entry_price'],'account_state':'NORMAL'})
    from ..registry import ModelRegistry
    registry=ModelRegistry(out/'validated_registry.sqlite3');rejected=False
    try:registry.register_validated(models[key],report,{},reviewer_attestation='0'*64)
    except ValueError:rejected=True
    assert rejected and not registry.list_validated()
    receipt={'status':'INSUFFICIENT_EVIDENCE','scope':'EXPLORATORY_RETROSPECTIVE','actual_archive_training_completed':True,
             'source_manifest_hash':content_hash(manifest),'report_hash':report['report_hash'],'data_hash':report['data_hash'],'plan_hash':report['plan_hash'],
             'quality':built['quality'],'coverage':built['coverage'],'partition_rows':manifest['partition_rows'],'comparisons':len(report['comparisons']),
             'wfo_blocks':len(report['plan']['folds']),'common_holdout_rows':report['plan']['common_holdout_rows'],'ablation_status':report['ablation_status'],
             'pre_holdout_choices':report['pre_holdout_choices'],'shadow_hash':snapshot['shadow_hash'],'shadow_side':snapshot['side'],'shadow_quantity':snapshot['quantity'],
             'registry_rejection_passed':rejected,'validated_registry_entries':0,'real_model_adoptions':0,'pit_certified':False,'execution_permitted':False,
             'two_run_raw_to_feature_reproducibility':'PASS','two_run_frozen_shadow_reproducibility':'PASS',
             'news':built['news'],'cost_assumptions':asdict(config),
             'model_comparison':[{'key':c['key'],'fit_rows':c['fit_rows'],'fitted_features':len(c['features_fitted']),'walk_forward_net':c['selection_net'],
                                  'holdout_metrics':c['holdout']['metrics'],'one_mnq':c['holdout']['one_mnq']} for c in report['comparisons']],
             'ohlc_replay':{k:v for k,v in replay.items() if k!='trades'}}
    receipt['artifact_hashes']={p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file() and p.suffix not in ('.sqlite3',) and p.name!='receipt.json'}
    write_json(out/'receipt.json',receipt)
    print(json.dumps({k:receipt[k] for k in ('status','partition_rows','comparisons','wfo_blocks','common_holdout_rows','ablation_status','report_hash','shadow_side','shadow_quantity')},indent=2))
    return receipt

def main():
    p=argparse.ArgumentParser();p.add_argument('--db',required=True);p.add_argument('--root',default='.');p.add_argument('--stage1-release',required=True);p.add_argument('--out',required=True)
    p.add_argument('--resume-postprocessing',action='store_true');p.add_argument('--news-jsonl');p.add_argument('--prepare-only',action='store_true');p.add_argument('--allow-exploratory-retrospective',action='store_true')
    args=p.parse_args()
    if not args.allow_exploratory_retrospective:p.error('Explicit --allow-exploratory-retrospective is required; this is not a PIT release')
    run(args.db,args.root,args.stage1_release,args.out,news_jsonl=args.news_jsonl,prepare_only=args.prepare_only,resume_postprocessing=args.resume_postprocessing)
if __name__=='__main__':main()
