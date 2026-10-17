"""No network/training: actual transferred LS ZIP -> guarded research datasets."""
import argparse,csv,gzip,hashlib,json,sys
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pandas as pd
from services.trading.bplus.evidence.work3_market import read_bundle,frame,completed_frames,attach_nq,shadow_inputs,sha,ROLE
from services.trading.bplus.evidence.asof import digest
from services.axis2_stage1.pit import join_frame


def run(bundle,audit,release,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    objects,receipt=read_bundle(bundle,json.loads(Path(audit).read_text()))
    nq=frame(objects['NQZ26']);new_mnq=frame(objects['MNQZ26']);mnq=new_mnq.copy();frames=completed_frames(nq)
    mnq_frames=completed_frames(new_mnq)
    input_hashes={'zip':sha(Path(bundle).read_bytes()),'audit':sha(Path(audit).read_bytes())}
    old=None
    if release:
        release=Path(release);path=release/'mnq_axis1_1m.csv.gz';input_hashes['preserved_mnq']=sha(path.read_bytes())
        old=pd.read_csv(path,compression='gzip',dtype={'local_close_label':str})
        if set(old.contract)!= {'MNQZ26'} or len(old)!=31809:raise ValueError('PRESERVED_31809_MNQ_RELEASE_REQUIRED')
        old=old[['contract','decision_time_utc','session_date','segment_id','open','high','low','close','volume','price_received_at_utc']].copy()
        old['source_hash']=input_hashes['preserved_mnq'];old['source_role']=ROLE
        # Existing source is never edited or silently corrected. Derived union
        # rejects duplicate decisions instead of overwriting one source.
        mnq=pd.concat([old,mnq],ignore_index=True).sort_values('decision_time_utc').reset_index(drop=True)
        if mnq.decision_time_utc.duplicated().any():raise ValueError('OVERLAPPING_OR_REVISED_MNQ_REQUIRES_QUARANTINE')
    retro=attach_nq(mnq,frames,mode='EXPLORATORY_RETROSPECTIVE')
    strict=attach_nq(mnq,frames)
    # Base OHLCV remain retrospective targets/audit only, never strict inputs.
    for k in ('open','high','low','close','volume'):strict=strict.drop(columns=k)
    outputs={}
    def save(name,table):
        raw=table.to_csv(index=False).encode();data=gzip.compress(raw,mtime=0)
        path=out/(name+'.csv.gz');path.write_bytes(data);outputs[path.name]={'sha256':sha(data),'rows':len(table)}
    save('mnq_nq_retrospective',retro);save('mnq_nq_strict_receipt',strict)
    for minutes,table in frames.items():save('nq_completed_'+str(minutes)+'m',table)
    for minutes,table in mnq_frames.items():save('mnq_new_completed_'+str(minutes)+'m',table)
    from services.trading.core import Bar
    from services.trading.bplus.technical import features
    from services.trading.bplus.quant.contract import timestamp
    descriptive={}
    for symbol,table in [('NQZ26',frames[5]),('MNQZ26',mnq_frames[5])]:
        records=table.to_dict('records')[-200:]
        bars=[Bar(timestamp(r['decision_time_utc']),r['open'],r['high'],r['low'],r['close'],r['volume']) for r in records]
        descriptive[symbol]={'frame':'5m','features':features(bars),'pit_verified':False,'execution_permitted':False,
          'daily_MA20_50_100_200':'UNAVAILABLE_INSUFFICIENT_DAILY_HISTORY','weekly_analysis':'UNAVAILABLE_INCOMPLETE_OFFICIAL_SESSIONS'}
    (out/'descriptive_technical.json').write_text(json.dumps(descriptive,indent=2)+'\n')
    macro_report={'status':'NOT_SUPPLIED','measured_historical_receipts':0,'operational_pit_approved':False}
    if release:
        epath=release/'axis1_feature_events.csv';rpath=release/'feature_registry.json'
        events=pd.read_csv(epath);registry=json.loads(rpath.read_text());input_hashes.update(macro_events=sha(epath.read_bytes()),macro_registry=sha(rpath.read_bytes()))
        combined,joined=join_frame(retro,events,registry)
        combined['macro_availability_scope']='PUBLICATION_HISTORY_NOT_HISTORICAL_SYSTEM_RECEIPT'
        combined['model_approved']=False;save('mnq_nq_macro_publication_history',combined)
        macro_report={'status':'PUBLICATION_HISTORY_RESEARCH_ONLY','event_rows':len(events),
          'features':len(registry),'joined_nonmissing_cells':joined['nonmissing_feature_cells'],
          'measured_historical_receipts':0,'operational_pit_approved':False}
    # Finite gate evaluation on ONLY the newly supplied 360 target bars. No
    # model inference/re-training or replay of the exposed 2,325 WFO rows.
    new_times=set(frame(objects['MNQZ26']).decision_time_utc)
    gates=shadow_inputs(retro[retro.decision_time_utc.isin(new_times)],objects['NQZ26']['data_hash'])
    if any(r['strategy']!='NO_TRADE' or r['quantity'] or r['execution_permitted'] for r in gates):raise AssertionError('WORK3_RESEARCH_MUST_REMAIN_NO_TRADE')
    (out/'new_mnq_shadow_gates.json').write_text(json.dumps(gates,indent=2)+'\n')
    outputs['new_mnq_shadow_gates.json']={'sha256':sha((out/'new_mnq_shadow_gates.json').read_bytes()),'rows':len(gates)}
    dictionary={'version':'work3.data.dictionary.v1','source_role':ROLE,'clock_policy':'CHICAGO_END_LABEL_HYPOTHESIS_NOT_OFFICIAL',
      'NQ_role':'NQZ26_SINGLE_CONTRACT_ANALYSIS_NOT_CONTINUOUS','MNQ_role':'MNQZ26_ACTUAL_TARGET_REFERENCE',
      'strict_model_input_columns':[f'nq_{n}m_close' for n in frames],
      'retrospective_ohlcv_role':'TARGET_REFERENCE_OR_AUDIT_NOT_STRICT_RECEIPT_FEATURES',
      'available_at_rule':'MAX_ALL_CONSTITUENT_SOURCE_RECEIPTS_AND_COMPLETED_BAR_END',
      'gap_policy':'NO_FILL_NO_CROSS_SEGMENT_AGGREGATES_NO_STALE_CARRY',
      'macro_role':'EXISTING_TWO_CPI_PUBLICATION_HISTORY_FEATURES_NOT_MEASURED_RECEIPT_PIT',
      'training_performed':False,'forward_oos':False,'execution_permitted':False}
    (out/'data_dictionary.json').write_text(json.dumps(dictionary,indent=2)+'\n')
    receipt.update(input_sha256=input_hashes,outputs=outputs,macro=macro_report,
      combined_mnq_rows=len(mnq),old_mnq_rows=len(old) if old is not None else 0,new_mnq_rows=len(new_mnq),
      nq_completed_bars={str(k):len(v) for k,v in frames.items()},
      mnq_new_completed_bars={str(k):len(v) for k,v in mnq_frames.items()},
      retrospective_rows_with_nq=int((retro.nq_features_present>0).sum()),
      retrospective_exact_1m_pairs=int(retro.nq_1m_close.notna().sum()),
      strict_visible_nq_feature_cells=int(strict.nq_features_present.sum()),
      shadow_evaluations=len(gates),shadow_no_trade=len(gates),shadow_hash=digest(gates),
      new_model_fits=0,real_forward_rows=0,G_INT3='BLOCKED',approved_models=0,approved_strategies=0,
      output_identity_hash=digest(outputs),execution_permitted=False)
    (out/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    (out/'execution.json').write_text(json.dumps({'executed_at_utc':datetime.now(timezone.utc).isoformat(),'output_identity_hash':receipt['output_identity_hash'],'execution_permitted':False},indent=2)+'\n')
    if release and sha((release/'mnq_axis1_1m.csv.gz').read_bytes())!=input_hashes['preserved_mnq']:raise AssertionError('SOURCE_MUTATION_FORBIDDEN')
    return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--zip',required=True);p.add_argument('--audit',default='docs/competition2026/work3/ls_nq_mnq_sanitized_audit_2026-10-17.json')
    p.add_argument('--stage1-release');p.add_argument('--out',required=True);a=p.parse_args()
    print(json.dumps(run(a.zip,a.audit,a.stage1_release,a.out),indent=2))
