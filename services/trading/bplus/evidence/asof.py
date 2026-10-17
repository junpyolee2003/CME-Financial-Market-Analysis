"""Independent time/provenance audit for analysis, not a source attestation."""
import hashlib,json,math,re
from datetime import datetime,timezone


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def utc(value):
    t=datetime.fromisoformat(value.replace('Z','+00:00'))
    if t.tzinfo is None or t.utcoffset().total_seconds()!=0:raise ValueError('EXPLICIT_UTC_REQUIRED')
    return t


def snapshot(records,decision,*,contract='MNQZ26',max_age_seconds=86400):
    """Latest observation then revision; an unknown receipt is never PIT_READY.

    Unknown/missing records remain masked. Publication estimates retain their
    source class even when numerically as-of; a receipt cannot be backdated.
    """
    now=utc(decision);eligible={};excluded=[]
    for r in records:
        name=r['name']
        try:
            if not re.fullmatch(r'(?:MNQ|NQ)[FGHJKMNQUVXZ]\d{2}',r['contract']):raise ValueError('EXACT_CONTRACT_REQUIRED')
            if r['contract']!=contract:raise ValueError('CONTRACT_MISMATCH')
            if not re.fullmatch('[a-f0-9]{64}',r['source_sha256']) or not r['version']:raise ValueError('SOURCE_IDENTITY_REQUIRED')
            observed,published,available=map(utc,(r['observed_at'],r['published_at'],r['available_at']))
            receipt=utc(r['received_at']) if r.get('received_at') else None
            corrected=utc(r['corrected_at']) if r.get('corrected_at') else published
            if available<max(published,corrected,receipt or published):raise ValueError('BACKDATED_AVAILABILITY')
            if max(observed,available)>now:raise ValueError('FUTURE_INFORMATION')
            if (now-observed).total_seconds()>max_age_seconds:raise ValueError('STALE')
            if not math.isfinite(r['value']):raise ValueError('NONFINITE')
            if not receipt or r.get('receipt_kind')!='FIRST_LIVE_RECEIPT':raise ValueError('NOT_MEASURED_HISTORICAL_RECEIPT')
            key=(observed,available,str(r.get('revision','0')))
            previous=eligible.get(name)
            if previous and previous[0]==key and previous[1]['value']!=r['value']:raise ValueError('REVISION_CONFLICT')
            if not previous or key>previous[0]:eligible[name]=(key,r)
        except (KeyError,TypeError,ValueError) as e:
            excluded.append({'name':name,'reason':str(e)})
    # A visible conflict makes the entire feature unusable, not first-row-wins.
    conflicted={x['name'] for x in excluded if x['reason']=='REVISION_CONFLICT'}
    for name in conflicted:eligible.pop(name,None)
    selected={n:r for n,(_,r) in sorted(eligible.items())}
    out={'decision_time_utc':decision,'contract':contract,'values':{n:r['value'] for n,r in selected.items()},
         'provenance':selected,'excluded':sorted(excluded,key=lambda x:(x['name'],x['reason'])),
         'no_trade':not bool(selected),'execution_permitted':False}
    return {**out,'input_hash':digest(sorted(records,key=lambda r:digest(r))),'snapshot_hash':digest(out)}
