"""Explicit clock-hypothesis comparison; never an LS clock attestation."""
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
import re
from .asof import digest,utc


def hypothesis_close(label,*,zone='America/Chicago',bar_label='END'):
    if not re.fullmatch(r'\d{14}',str(label)) or bar_label not in ('START','END'):raise ValueError('MINUTE_LABEL_AND_EXPLICIT_POLICY_REQUIRED')
    local=datetime.strptime(label,'%Y%m%d%H%M%S')
    if local.second:raise ValueError('MINUTE_ALIGNMENT_REQUIRED')
    z=ZoneInfo(zone);a,b=local.replace(tzinfo=z,fold=0),local.replace(tzinfo=z,fold=1)
    if a.utcoffset()!=b.utcoffset():raise ValueError('DST_AMBIGUOUS_OR_NONEXISTENT')
    result=a.astimezone(timezone.utc)
    if result.astimezone(z).replace(tzinfo=None)!=local:raise ValueError('DST_NONEXISTENT')
    return result+timedelta(minutes=1 if bar_label=='START' else 0)


def compare_exports(nq,mnq,*,zone='America/Chicago',bar_label='END'):
    nqs,mnqs=nq['symbol'],mnq['symbol']
    if not re.fullmatch(r'NQ[FGHJKMNQUVXZ]\d{2}',nqs) or not re.fullmatch(r'MNQ[FGHJKMNQUVXZ]\d{2}',mnqs):raise ValueError('SEPARATE_NQ_AND_MNQ_CONTRACTS_REQUIRED')
    if nqs[-3:]!=mnqs[-3:]:raise ValueError('EXPIRY_MISMATCH')
    def index(data):
        out={};masked=0
        for r in data['records']:
            if r.get('symbol')!=data['symbol']:raise ValueError('RECORD_CONTRACT_MISMATCH')
            stamp=hypothesis_close(r['provider_local_label'],zone=zone,bar_label=bar_label)
            received=utc(r['source_received_at_utc'])
            if r.get('quarantined') or stamp>received:masked+=1;continue
            if stamp in out:raise ValueError('DUPLICATE_CLOCK')
            price=Decimal(str(r['close']))
            if not price.is_finite() or price<=0 or price%Decimal('.25'):raise ValueError('INVALID_CONTRACT_PRICE')
            out[stamp]=r
        return out,masked
    left,a=index(nq);right,b=index(mnq);shared=sorted(set(left)&set(right));rows=[]
    for t in shared:
        x,y=left[t],right[t]
        rows.append({'close_time_utc_candidate':t.isoformat(),'nq_contract':nqs,'mnq_contract':mnqs,
          'nq_close':x['close'],'mnq_close':y['close'],'nq_minus_mnq_points':str(Decimal(x['close'])-Decimal(y['close'])),
          'nq_received_at_utc':x['source_received_at_utc'],'mnq_received_at_utc':y['source_received_at_utc'],
          'same_instant_verified':False,'role':'HYPOTHETICAL_BAR_ALIGNMENT_NOT_LIVE_BASIS','execution_permitted':False})
    r={'version':'work2.clock.alignment.v1','zone_hypothesis':zone,'bar_label_hypothesis':bar_label,'nq_rows':len(left),'mnq_rows':len(right),
       'masked_rows':a+b,'shared_completed_labels':len(rows),'rows':rows,'official_clock_verified':False,
       'continuous_chain_verified':False,'spread_is_trade_signal':False,'execution_permitted':False}
    return {**r,'alignment_hash':digest(r)}
