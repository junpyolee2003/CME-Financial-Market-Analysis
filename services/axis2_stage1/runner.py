"""Offline Stage 1 release. No account, broker, strategy or order code is imported."""
from __future__ import annotations
import argparse,gzip,hashlib,json
from pathlib import Path
import pandas as pd
from .market_qa import qa_prices,sha
from .pit import join_frame
from .sources import cpi_events,source_eligibility,fetch_evidence


def temporal_split(frame,horizon=15,embargo=15):
    """Whole-session chronological 70/15/15 split; targets cannot cross segments.

    Purge training/validation targets at the next partition. Embargo the first
    15 chronological minutes of validation/test. Missing future bars stay null.
    """
    p=frame.copy();t=pd.to_datetime(p.decision_time_utc,utc=True)
    sessions=sorted(p.session_date.unique());n=len(sessions)
    if n<3:raise ValueError('THREE_SESSIONS_REQUIRED')
    a=max(1,min(n-2,int(n*.70)));b=max(a+1,min(n-1,int(n*.85)))
    mapping={s:('train' if i<a else 'validation' if i<b else 'test') for i,s in enumerate(sessions)}
    p['partition']=p.session_date.map(mapping);p['split']=p.partition
    for h in (5,15):
        lookup={(r.segment_id,r.decision_time_utc):r.close for r in p.itertuples()}
        ends=t+pd.Timedelta(minutes=h)
        future=pd.Series([lookup.get((seg,stamp.isoformat())) for seg,stamp in zip(p.segment_id,ends)],index=p.index,dtype=float)
        p[f'target_return_{h}m']=future/p.close-1
        p[f'target_end_{h}m_utc']=[stamp.isoformat() if pd.notna(v) else None for stamp,v in zip(ends,future)]
        p[f'target_return_{h}m__missing']=future.isna()
    cuts=[t[p.partition.eq(k)].iloc[0] for k in ('validation','test')]
    for label,cut in zip(('validation','test'),cuts):
        purge=(t<cut)&((t+pd.Timedelta(minutes=horizon))>=cut)
        p.loc[purge,'split']='PURGED'
        p.loc[p.partition.eq(label)&(t<cut+pd.Timedelta(minutes=embargo)),'split']='EMBARGO'
    counts=p['split'].value_counts().to_dict()
    for prior,nextpart in [('train','validation'),('validation','test')]:
        cut=t[p.partition.eq(nextpart)].iloc[0]
        for h in (5,15):
            ends=pd.to_datetime(p.loc[p.split.eq(prior),f'target_end_{h}m_utc'],utc=True)
            if (ends>=cut).any():raise AssertionError('TARGET_SPLIT_LEAK')
    return p,{'method':'WHOLE_SESSION_CHRONOLOGICAL_70_15_15','sessions':n,'cut_sessions':[sessions[a],sessions[b]],
              'purge_minutes':horizon,'embargo_minutes':embargo,'row_counts':{k:int(v) for k,v in counts.items()},
              'target_split_violations':0,'targets_are_not_features':True}


def completed_context(prices,aggregates):
    p=prices.copy()
    for minutes,agg in aggregates:
        for column in ('open','high','low','close','volume','feature_available_at_utc'):
            p[f'm{minutes}__{column}']=None
        for segment,g in p.groupby('segment_id',sort=False):
            a=agg.loc[agg.segment_id.eq(segment)].copy()
            if a.empty:continue
            left=pd.DataFrame({'_time':pd.to_datetime(g.decision_time_utc,utc=True),'_index':g.index})
            a['_time']=pd.to_datetime(a.decision_time_utc,utc=True)
            merged=pd.merge_asof(left.sort_values('_time'),a.sort_values('_time'),on='_time',direction='backward')
            for c in ('open','high','low','close','volume','feature_available_at_utc'):
                p.loc[merged._index.to_numpy(),f'm{minutes}__{c}']=merged[c].to_numpy()
        p[f'm{minutes}__missing']=p[f'm{minutes}__close'].isna()
    return p


def dictionary(frame,registry):
    result=[]
    for c in frame:
        role='PROVENANCE'
        if c.startswith('target_'):role='TARGET'
        elif c in ('partition','split'):role='SPLIT'
        elif c.startswith('axis1__') and c.count('__')==1:role='FEATURE'
        elif c in ('open','high','low','close','volume','return_1m') or c.startswith(('m5__','m15__')):role='PRICE_FEATURE_CONDITIONAL_CLOCK'
        if c.endswith('__feature_available_at_utc'):role='PROVENANCE'
        if c.endswith(('__missing',)) or c in ('segment_start','session_complete_under_regular_template'):role='MASK'
        key=c.removeprefix('axis1__').split('__')[0]
        unit=registry.get(key,{}).get('unit','') if role=='FEATURE' else ''
        if c.endswith('_utc') or c=='utc_close_candidate':unit='UTC_ISO8601'
        if c.endswith('__age_seconds'):unit='SECONDS'
        if c.endswith('__observed_for'):unit='OBSERVATION_MONTH_START_DATE'
        if role=='MASK' or c in ('execution_permitted','research_approved','axis1_features_attached'):unit='BOOLEAN'
        if c=='return_1m' or c.startswith('target_return_') and not c.endswith('__missing'):unit='DECIMAL_RETURN'
        if c in ('open','high','low','close') or c.endswith(('__open','__high','__low','__close')):unit='MNQ_INDEX_POINTS'
        if c=='volume' or c.endswith('__volume'):unit='MNQ_CONTRACTS_RECORDED_BY_LS'
        result.append({'column':c,'role':role,'unit':unit,'dtype':str(frame[c].dtype),
                       'source':registry.get(key,{}).get('source_id','LS_MNQZ26_CONDITIONAL' if role.startswith('PRICE') else 'DERIVED_OR_PROVENANCE'),
                       'availability_rule':'available_at_utc <= decision_time_utc; targets excluded from model inputs',
                       'null_policy':'NULL_AND_EXPLICIT_MASK_NO_FORWARD_FILL_ACROSS_SEGMENTS' if role.startswith(('FEATURE','PRICE','TARGET')) else 'AS_RECORDED'})
    return result


def run(args):
    out=Path(args.out_dir);out.mkdir(parents=True,exist_ok=True)
    evidence=Path(args.evidence_dir)
    if getattr(args,'fetch_evidence',False):fetch_evidence(evidence)
    p,a5,a15,gaps,sessions,qa=qa_prices(args.db,args.candidate,args.price_only,args.release_manifest)
    events,registry,proof,revisions=cpi_events(evidence)
    catalog=source_eligibility(args.repo_root,registry,events)
    enriched=completed_context(p,[(5,a5),(15,a15)])
    joined,pit_report=join_frame(enriched,events,registry)
    joined,split_report=temporal_split(joined)
    frames={'mnq_axis1_1m.csv.gz':joined,'mnq_axis1_5m.csv.gz':temporal_split(join_frame(a5,events,registry)[0])[0],
            'mnq_axis1_15m.csv.gz':temporal_split(join_frame(a15,events,registry)[0])[0],
            'axis1_feature_events.csv':events,'axis1_source_eligibility.csv':catalog,
            'vintage_revision_audit.csv':revisions,'mnq_continuity_boundaries.csv':gaps,'mnq_sessions.csv':sessions}
    for name,frame in frames.items():
        data=frame.to_csv(index=False,float_format='%.12g',lineterminator='\n').encode()
        (out/name).write_bytes(gzip.compress(data,mtime=0) if name.endswith('.gz') else data)
    def write(name,value):
        (out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    write('feature_registry.json',registry);write('data_dictionary.json',dictionary(joined,registry))
    write('aggregate_dictionaries.json',{name:dictionary(frame,registry) for name,frame in frames.items() if name.startswith('mnq_axis1_') and not name.startswith('mnq_axis1_1m')})
    write('mnq_quality.json',qa);write('pit_validation.json',pit_report);write('split_validation.json',split_report)
    write('source_evidence.json',proof)
    blocks=['LS official bar timezone/end-label definition remains unconfirmed',
            'Full instrument-specific special-hours and no-trade/missing-bar policy not independently attested',
            'Single contract post-thin-period filter is not a certified continuous front-month rollover map',
            'Historical public CPI availability plus 60s research buffer is not measured historical system/feed receipt']
    report={'stage1':'BLOCKED','A':'COMPLETED_CONDITIONAL_MNQ_CLOCK_CALENDAR','B':'COMPLETED_SOURCE_QUALIFICATION',
            'C':'REAL_TWO_FEATURE_PIT_JOIN_COMPLETED_CONDITIONAL_PRICE_CLOCK','actual_rows_1m':len(joined),
            'actual_rows_5m':len(a5),'actual_rows_15m':len(a15),'pit_features':len(registry),'real_event_rows':len(events),
            'approved_for_unqualified_research':False,'execution_permitted':False,'blocks':blocks,
            'price_only_misrepresented_as_integrated':False,'synthetic_data_used':False,
            'source_class_counts':catalog.pit_class.value_counts().to_dict(),
            'price_range_utc':[joined.decision_time_utc.iloc[0],joined.decision_time_utc.iloc[-1]]}
    write('stage1_decision.json',report)
    readme=f'''# Axis 2 Stage 1 real-data release\n\nStatus: **BLOCKED** for unqualified Stage 1 approval. A and C are conditionally implemented; B source qualification completed.\n\nActual MNQ rows: {len(joined):,} (1m), {len(a5):,} (5m), {len(a15):,} (15m). Real CPI features: {len(registry)}; archived publication event rows: {len(events)}.\n\nThe final source bar 20261015012000 is quarantined: its first collection precedes its hypothesized close. Original files remain unchanged. No repeated tick collection, broker access or orders occurred.\n\nCPI features are slow macro context, not 5/10 minute forecasts. Values come from BLS archived Table 1 NSA indexes. Availability is explicit publication + 60 seconds, a research buffer, not measured feed latency. Real revisions in these three archives: {int(revisions.is_revised.sum())}. Current FRED values, date-only ALFRED, historical news and other unqualified sources are excluded, never synthesized.\n\nTraining inputs must use data_dictionary.json roles FEATURE or PRICE_FEATURE_CONDITIONAL_CLOCK; TARGET, SPLIT, MASK and provenance are separate. Targets look forward 5/15 minutes within the same uninterrupted segment; they are never predictor inputs. Split masks and target-end columns must be honored.\n\n5m/15m context uses completed bars in the same segment only. Raw prices were collected retrospectively; this is conditional historical research, not historical feed-receipt replay. Daily templates cannot certify special holiday hours. No forward fill across gaps. No model performance or profitability is claimed.\n\nBlocking conditions:\n'''+'\n'.join('- '+b for b in blocks)+'\n\nReproduce: python -m services.axis2_stage1.runner --help (see GitHub runner guide). CSV gzip mtime is fixed to zero; manifest SHA256 verifies exact artifacts.\n'
    (out/'README.md').write_text(readme,encoding='utf-8')
    inputs={Path(x).name:sha(x) for x in [args.db,args.candidate,args.price_only,args.release_manifest]}
    for f in sorted(evidence.glob('*.html')):inputs['evidence/'+f.name]=sha(f)
    code={f.name:sha(f) for f in sorted(Path(__file__).parent.glob('*.py'))}
    outputs={f.name:sha(f) for f in sorted(out.iterdir()) if f.is_file() and f.name!='release_manifest.json'}
    manifest={'schema_version':'axis2_stage1_abc_v1','baseline_github_head':getattr(args,'baseline_head',''),
              'input_sha256':inputs,'supplied_attachment_sha256':{f.name:sha(f) for f in sorted(Path(args.db).parent.iterdir()) if f.is_file() and f.suffix in ('.py','.md','.csv','.json','.sqlite3')},'code_sha256':code,'output_sha256':outputs,'decision':report,
              'evidence_retrieved_now_not_backdated':True,'reproducibility':'same exact inputs and code -> same CSV/JSON/gzip bytes'}
    write('release_manifest.json',manifest)
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('db','candidate','price-only','release-manifest','evidence-dir','out-dir'):
        parser.add_argument('--'+key,required=True)
    parser.add_argument('--repo-root',default=str(Path(__file__).resolve().parents[2]))
    parser.add_argument('--baseline-head',default='')
    parser.add_argument('--fetch-evidence',action='store_true',help='Explicit public HTTP fetch only; default offline cached evidence')
    args=parser.parse_args();result=run(args);print(json.dumps(result['decision'],indent=2))

if __name__=='__main__':main()
