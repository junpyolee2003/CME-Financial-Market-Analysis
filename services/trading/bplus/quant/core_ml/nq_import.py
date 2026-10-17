"""Offline vendor export contract. User-supplied provenance is not certification.

No vendor account access, subscriptions or downloads. Genuine source artifacts
and roll chain are required; caller must independently review vendor evidence.
"""
import csv,json,math,re,hashlib
from pathlib import Path
from datetime import timedelta
from ..contract import timestamp

REQUIRED=('provider','source_url','license_reference','source_sha256','roll_policy_id','adjustment_policy_id','bar_label','source_role')

def load_nq(path,manifest):
    if any(not manifest.get(k) for k in REQUIRED) or manifest['source_role']!='NQ_CONTINUOUS_ANALYTICAL' or manifest['bar_label']!='UTC_CLOSE':raise ValueError('VERIFIABLE_VENDOR_MANIFEST_REQUIRED')
    path=Path(path)
    if hashlib.sha256(path.read_bytes()).hexdigest()!=manifest['source_sha256']:raise ValueError('VENDOR_HASH_MISMATCH')
    rows=list(csv.DictReader(path.open()));previous=None
    for r in rows:
        t=timestamp(r['close_time_utc'])
        if t.second or t.microsecond:raise ValueError('COMPLETED_MINUTE_GRID_REQUIRED')
        if previous and t<=previous:raise ValueError('DUPLICATE_OR_UNORDERED_NQ')
        if r.get('instrument')!='NQ_CONTINUOUS' or not re.fullmatch(r'NQ[HMUZ]\d{1,4}',r.get('underlying_contract','')):raise ValueError('GENUINE_NQ_CHAIN_REQUIRED')
        if r.get('roll_policy_id')!=manifest['roll_policy_id'] or r.get('adjustment_policy_id')!=manifest['adjustment_policy_id']:raise ValueError('ROW_ROLL_POLICY_MISMATCH')
        if not r.get('received_at') or timestamp(r['received_at'])<t or timestamp(r['available_at'])<timestamp(r['received_at']):raise ValueError('ACTUAL_RECEIPT_AVAILABILITY_REQUIRED')
        prices=[float(r[k]) for k in ('open','high','low','close')];vol=float(r['volume'])
        if not all(math.isfinite(v) for v in prices+[vol]) or min(prices)<=0 or vol<0 or prices[2]>min(prices[0],prices[3]) or prices[1]<max(prices[0],prices[3]):raise ValueError('INVALID_NQ_OHLCV')
        if vol%1 or (manifest['adjustment_policy_id']=='UNADJUSTED' and any(abs(v*4-round(v*4))>1e-8 for v in prices)):raise ValueError('VOLUME_OR_UNADJUSTED_TICK_ERROR')
        r['close_time_utc']=t.isoformat();r['received_at']=timestamp(r['received_at']).isoformat();r['available_at']=timestamp(r['available_at']).isoformat()
        r['source_role']='NQ_CONTINUOUS_ANALYTICAL';previous=t
    return rows,{'rows':len(rows),'independent_source_review':'REQUIRED_NOT_AUTOMATIC','continuous_verified':False,'execution_permitted':False,
        'six_month_coverage':bool(rows and timestamp(rows[-1]['close_time_utc'])-timestamp(rows[0]['close_time_utc'])>=timedelta(days=183))}

def aggregate(rows,minutes):
    if minutes not in (5,10,15,60):raise ValueError('INTRADAY_AGGREGATION_ONLY')
    groups={}
    for r in rows:
        t=timestamp(r['close_time_utc']);end=t+timedelta(minutes=(-t.minute)%minutes)
        key=(end.isoformat(),r['underlying_contract'],r['roll_policy_id'],r['adjustment_policy_id'])
        groups.setdefault(key,[]).append(r)
    out=[]
    for key,rs in sorted(groups.items()):
        times=[timestamp(r['close_time_utc']) for r in rs]
        if len(rs)!=minutes or times[-1]!=timestamp(key[0]) or any(b-a!=timedelta(minutes=1) for a,b in zip(times,times[1:])):continue
        out.append({**rs[-1],'open':float(rs[0]['open']),'high':max(float(r['high']) for r in rs),'low':min(float(r['low']) for r in rs),
            'close':float(rs[-1]['close']),'volume':sum(float(r['volume']) for r in rs),
            'received_at':max((r['received_at'] for r in rs),key=timestamp),
            'available_at':max((r['available_at'] for r in rs),key=timestamp)})
    return out

def paired_asof(nq,mnq,decision,*,max_age_seconds=60):
    now=timestamp(decision)
    if mnq.get('instrument')!='MNQ_CONTRACT' or nq.get('instrument')!='NQ_CONTINUOUS':raise ValueError('DISTINCT_PRICE_DOMAINS_REQUIRED')
    if mnq.get('contract')!='M'+str(nq.get('underlying_contract')):raise ValueError('SAME_EXPIRY_PAIR_REQUIRED_NOT_CURVE_CARRY')
    if nq.get('adjustment_policy_id')!='UNADJUSTED':raise ValueError('ADJUSTED_NQ_CANNOT_SET_MNQ_ORDER_LEVEL')
    for r in (nq,mnq):
        # A row can carry an apparently valid available_at supplied by an
        # upstream adapter even when its first receipt happened later.
        # Pair-level as-of checks must not trust availability alone.
        observed=timestamp(r['close_time_utc'])
        received=timestamp(r['received_at'])
        available=timestamp(r['available_at'])
        if received < observed or available < received or available > now:
            raise ValueError('PAIR_RECEIPT_AVAILABILITY_CLOCK_INVALID')
        if not 0 <= (now-observed).total_seconds() <= max_age_seconds:
            raise ValueError('STALE_OR_UNAVAILABLE_PAIR')
    if timestamp(nq['close_time_utc'])!=timestamp(mnq['close_time_utc']):raise ValueError('CONTEMPORANEOUS_PAIR_REQUIRED')
    return {'analytical_basis_points':float(mnq['close'])-float(nq['close']),'order_price_mapping_approved':False}

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--csv',required=True);p.add_argument('--manifest',required=True);a=p.parse_args()
    rows,status=load_nq(a.csv,json.loads(Path(a.manifest).read_text()));print(json.dumps(status))
