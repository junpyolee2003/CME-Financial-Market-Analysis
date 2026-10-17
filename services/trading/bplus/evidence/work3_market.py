"""Transferred LS historical evidence -> immutable, non-trading research inputs.

The original o3103 response issuer, local clock and continuous roll chain are
NOT authenticated by a JSON hash. All conversions retain the explicit clock
hypothesis and all source receipts; no reconstruction of first-live receipt.
"""
import csv,gzip,hashlib,io,json,re
from bisect import bisect_right
from collections import Counter
from datetime import datetime,timedelta
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile
import pandas as pd
from services.axis2_stage1.market_qa import aggregate,session_date,regular_open
from .asof import digest,utc
from .clock_alignment import hypothesis_close,compare_exports
from ..w3.shadow import input_gate

VERSION='work3.transferred.market.v1'
ROLE='REAL_SINGLE_CONTRACT_RETROSPECTIVE_CLOCK_UNATTESTED'


def sha(raw):return hashlib.sha256(raw).hexdigest()


def validate_export(p,*,symbol):
    if p.get('version')!='work2.ls.chart.archive.v1' or p.get('symbol')!=symbol or not re.fullmatch(r'(?:NQ|MNQ)[FGHJKMNQUVXZ]\d{2}',symbol):raise ValueError('EXACT_CONTRACT_EXPORT_REQUIRED')
    if p.get('source_class')!='HISTORICAL_BACKFILL_NOT_FIRST_LIVE_RECEIPT' or p.get('execution_permitted') is not False or p.get('official_clock_verified') is not False or p.get('continuous_series_verified') is not False:raise ValueError('HISTORICAL_UNATTESTED_LOCK_REQUIRED')
    rows=p.get('records');pages=p.get('pages')
    if not isinstance(rows,list) or not 1<=len(rows)<=20000 or not isinstance(pages,list) or len(pages)>101:raise ValueError('BOUNDED_MARKET_EXPORT_REQUIRED')
    if digest(rows)!=p.get('data_hash'):raise ValueError('MARKET_RECORD_HASH_MISMATCH')
    by_label={};receipts={};prior=None;gaps=[]
    def prices(r):
        values=[Decimal(str(r[k])) for k in ('open','high','low','close')]
        if any(not v.is_finite() or v<=0 or v%Decimal('.25') for v in values):raise ValueError('INVALID_QUARTER_TICK')
        o,h,l,c=values
        if l>min(o,c) or h<max(o,c) or h<l:raise ValueError('INVALID_OHLC')
        volume=Decimal(str(r['volume']))
        if not volume.is_finite() or volume<0 or volume!=int(volume):raise ValueError('INVALID_VOLUME')
        return (*values,int(volume))
    for page in pages:
        if page.get('symbol')!=symbol or page.get('execution_permitted') is not False:raise ValueError('PAGE_CONTRACT_OR_LOCK_MISMATCH')
        received=page.get('response_received_at_utc',page.get('source_received_at_utc'))
        at=utc(received)
        if page.get('requested_at_utc') and utc(page['requested_at_utc'])>at:raise ValueError('PAGE_RECEIPT_BEFORE_REQUEST')
        if not re.fullmatch('[a-f0-9]{64}',page.get('wire_response_sha256','')):raise ValueError('WIRE_DIGEST_REQUIRED')
        for r in page['bars']:
            label=r['local_date']+r['local_time'];v=prices(r)
            if label in by_label and by_label[label]!=v:raise ValueError('PAGE_REVISION_CONFLICT_REQUIRES_QUARANTINE')
            by_label[label]=v;receipts[label]=min(receipts.get(label,at),at)
    for r in rows:
        label=r['provider_local_label'];stamp=hypothesis_close(label)
        if r.get('symbol')!=symbol or type(r.get('quarantined')) is not bool or r['quarantined']:raise ValueError('CONTRACT_OR_QUARANTINE_NOT_ELIGIBLE')
        if prior is not None and stamp<=prior:raise ValueError('SORTED_UNIQUE_PROVIDER_LABELS_REQUIRED')
        if prior is not None and stamp-prior!=timedelta(minutes=1):gaps.append({'before':prior.isoformat(),'after':stamp.isoformat(),'delta_minutes':int((stamp-prior).total_seconds()/60)})
        if by_label.get(label)!=prices(r):raise ValueError('PAGE_RECORD_DISCREPANCY')
        if utc(r['source_received_at_utc'])!=receipts.get(label):raise ValueError('FIRST_OBSERVED_RECEIPT_NOT_PRESERVED')
        if utc(r['source_received_at_utc'])<stamp:raise ValueError('INCOMPLETE_OR_FUTURE_BAR_UNDER_HYPOTHESIS')
        prior=stamp
    if len(by_label)!=len(rows):raise ValueError('PAGE_RECORD_COVERAGE_MISMATCH')
    return {'symbol':symbol,'rows':len(rows),'pages':len(pages),'gaps':gaps,'data_hash':p['data_hash'],
      'source_received_first_utc':min(r['source_received_at_utc'] for r in rows),
      'source_received_last_utc':max(r['source_received_at_utc'] for r in rows),
      'invalid_rows':0,'official_clock_attested':False,'execution_permitted':False}


def read_bundle(path,expected):
    raw=Path(path).read_bytes()
    if len(raw)>16*1024*1024 or sha(raw)!=expected['zip_sha256']:raise ValueError('TRANSFERRED_ZIP_SHA_MISMATCH')
    blobs={};objects={}
    with ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        if len(names)!=3 or len(set(names))!=3:raise ValueError('EXACT_THREE_IMMUTABLE_JSON_INPUTS_REQUIRED')
        for info in z.infolist():
            if Path(info.filename).name!=info.filename or '\\' in info.filename or info.file_size>4*1024*1024 or info.is_dir():raise ValueError('UNSAFE_EVIDENCE_ZIP_MEMBER')
            body=z.read(info);p=json.loads(body)
            kind=p.get('symbol') or 'alignment'
            if kind in objects:raise ValueError('DUPLICATE_CONTRACT_EXPORT')
            blobs[kind]=sha(body);objects[kind]=p
    if set(objects)!={'NQZ26','MNQZ26','alignment'}:raise ValueError('NQ_MNQ_ALIGNMENT_REQUIRED')
    summaries={}
    for kind,key in [('NQZ26','n_q'),('MNQZ26','m_n_q')]:
        if blobs[kind]!=expected[key]['raw_json_sha256']:raise ValueError('TRANSFERRED_JSON_SHA_MISMATCH')
        summaries[kind]=validate_export(objects[kind],symbol=kind)
        if summaries[kind]['rows']!=expected[key]['rows']:raise ValueError('EXPECTED_RECORD_COUNT_MISMATCH')
    alignment=objects['alignment']
    if blobs['alignment']!=expected['alignment']['json_sha256'] or digest({k:v for k,v in alignment.items() if k!='alignment_hash'})!=alignment.get('alignment_hash'):raise ValueError('ALIGNMENT_CUSTODY_MISMATCH')
    nq,mnq=objects['NQZ26'],objects['MNQZ26']
    recomputed=compare_exports(nq,mnq,zone=alignment['zone_hypothesis'],bar_label=alignment['bar_label_hypothesis'])
    recomputed['input_sha256']={'nq':blobs['NQZ26'],'mnq':blobs['MNQZ26']};recomputed.pop('alignment_hash');recomputed['alignment_hash']=digest(recomputed)
    if recomputed!=alignment:raise ValueError('INDEPENDENT_ALIGNMENT_RECOMPUTATION_MISMATCH')
    return objects,{'version':VERSION,'zip_sha256':sha(raw),'input_sha256':blobs,'contracts':summaries,
      'paired_provider_labels':len(alignment['rows']),'alignment_hash':alignment['alignment_hash'],
      'official_clock_attested':False,'continuous_nq_verified':False,'real_forward_rows':0,
      'account_requests':0,'external_orders':0,'execution_permitted':False}


def frame(export):
    rows=[];prior=None;segment=-1
    for r in export['records']:
        t=hypothesis_close(r['provider_local_label'])
        if prior is None or t-prior!=timedelta(minutes=1):segment+=1
        rows.append({'contract':export['symbol'],'provider_local_label':r['provider_local_label'],
          'decision_time_utc':t.isoformat(),'session_date':session_date(t),'segment_id':segment,
          **{k:float(r[k]) for k in ('open','high','low','close')},'volume':int(r['volume']),
          'price_received_at_utc':r['source_received_at_utc'],'source_hash':export['data_hash'],
          'source_role':ROLE,'regular_template_match':regular_open(t),'execution_permitted':False})
        prior=t
    return pd.DataFrame(rows)


def completed_frames(prices):
    if prices.contract.nunique()!=1:raise ValueError('ONE_CONTRACT_PER_COMPLETED_FRAME_REQUIRED')
    result={};indexed={utc(r['decision_time_utc']):r for r in prices.to_dict('records')}
    for minutes in (1,5,10,15,60):
        agg=aggregate(prices,minutes)
        for i,r in agg.iterrows():
            end=utc(r.decision_time_utc);start=end-timedelta(minutes=minutes-1)
            path=[indexed[start+timedelta(minutes=j)] for j in range(minutes)]
            available=max([end]+[utc(x['price_received_at_utc']) for x in path])
            agg.loc[i,'feature_available_at_utc']=available.isoformat()
        agg['source_role']=ROLE;agg['official_clock_attested']=False
        agg['pit_verified']=False
        agg['analysis_contract']=prices.contract.iloc[0];result[minutes]=agg
    return result


def attach_nq(mnq,nq_frames,*,mode='STRICT_RECEIPT'):
    """Retrospective features are separate from receipt-visible model inputs."""
    if mode not in ('STRICT_RECEIPT','EXPLORATORY_RETROSPECTIVE'):raise ValueError('EXPLICIT_RESEARCH_MODE_REQUIRED')
    result=[];indices={}
    contracts=set(mnq.contract)
    if len(contracts)!=1 or not re.fullmatch(r'MNQ[FGHJKMNQUVXZ]\d{2}',next(iter(contracts))):raise ValueError('MNQ_TARGET_CONTRACT_REQUIRED')
    target=next(iter(contracts))
    for minutes,data in nq_frames.items():
        if data.empty:indices[minutes]=([],[]);continue
        nq_contracts=set(data.analysis_contract)
        if len(nq_contracts)!=1 or next(iter(nq_contracts))!='NQ'+target[3:]:raise ValueError('NQ_MNQ_EXPIRY_MISMATCH')
        records=data.to_dict('records');times=[utc(r['decision_time_utc']) for r in records]
        if any(b<=a for a,b in zip(times,times[1:])):raise ValueError('SORTED_UNIQUE_NQ_FRAME_REQUIRED')
        indices[minutes]=(times,records)
    for r in mnq.to_dict('records'):
        t=utc(r['decision_time_utc']);row=dict(r);observed=0
        anchor_times,anchor_rows=indices.get(1,([],[]));anchor_index=bisect_right(anchor_times,t)-1
        anchor=anchor_rows[anchor_index] if anchor_index>=0 else None
        active_segment=anchor['segment_id'] if anchor and 0<=(t-utc(anchor['decision_time_utc'])).total_seconds()<60 else None
        for minutes,(times,records) in indices.items():
            index=bisect_right(times,t)-1
            candidate=records[index] if index>=0 else None
            # Never carry the final prior-session feature across a data gap.
            age=(t-utc(candidate['decision_time_utc'])).total_seconds() if candidate else None
            visible=candidate is not None and active_segment is not None and candidate['segment_id']==active_segment and 0<=age<minutes*60 and (mode=='EXPLORATORY_RETROSPECTIVE' or (candidate.get('pit_verified') is True and utc(candidate['feature_available_at_utc'])<=t))
            stem=f'nq_{minutes}m'
            row[stem+'_close']=candidate['close'] if visible else None
            row[stem+'_missing']=not visible
            row[stem+'_available_at_utc']=candidate['feature_available_at_utc'] if candidate else None
            row[stem+'_bar_close_candidate_utc']=candidate['decision_time_utc'] if candidate else None
            observed+=visible
        row.update(nq_features_present=observed,research_mode=mode,model_approved=False,execution_permitted=False)
        result.append(row)
    return pd.DataFrame(result)


def shadow_inputs(joined,nq_hash):
    outputs=[]
    for r in joined.astype(object).where(pd.notnull(joined),None).to_dict('records'):
        stamp=r.get('nq_1m_bar_close_candidate_utc');receipt=r.get('nq_1m_available_at_utc')
        inputs={'nq':{'observed_at_utc':stamp,'published_at_utc':stamp,'received_at_utc':receipt,
          'available_at_utc':receipt,'pit_verified':False,'source_id':'LS_O3103_NQZ26_BACKFILL',
          'source_hash':nq_hash,'version':VERSION,'instrument_role':'NQ_SINGLE_CONTRACT_ANALYSIS_ONLY'}} if stamp and receipt else {}
        gate=input_gate(inputs,r['decision_time_utc'])
        outputs.append({'decision_time_utc':r['decision_time_utc'],'feature_hash':digest(r),
          'strategy':gate['strategy'],'quantity':gate['quantity'],'blockers':gate['blockers'],
          'gate_hash':digest(gate),'execution_permitted':False})
    return outputs
