"""OVC-only completed minutes under an explicit, fail-closed source policy.

o3103 is a comparison series, not a second definition of an OVC minute.
No price/volume tolerance, synthetic history, clock override or order release.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
import json, os, re, sqlite3
from pathlib import Path

UTC=timezone.utc
FIELDS=('open','high','low','close','volume')

def stamp(value):
    t=datetime.fromisoformat(str(value).replace('Z','+00:00'))
    if t.tzinfo is None:raise ValueError('UTC_CLOCK_REQUIRED')
    return t.astimezone(UTC)

def clock_disagreement_delta(frame, contract):
    """Signed KST minus exchange seconds for diagnostic reporting only.

    Never changes trade validation, bucket attribution, or execution rights.
    Return None when clocks are absent, invalid, ambiguous, or inconsistent.
    """
    b=frame.get('body',{});h=frame.get('header',{})
    if h.get('tr_cd')!='OVC' or str(b.get('symbol','')).strip()!=contract:
        return None
    def convert(date_key,time_key,zone):
        raw=str(b.get(date_key,''))+str(b.get(time_key,''))
        if not re.fullmatch(r'\d{14}',raw):return None
        try:
            naive=datetime.strptime(raw,'%Y%m%d%H%M%S')
            tz=ZoneInfo(zone)
            a=naive.replace(tzinfo=tz,fold=0)
            other=naive.replace(tzinfo=tz,fold=1)
            if a.utcoffset()!=other.utcoffset():return None
            if a.astimezone(tz).replace(tzinfo=None)!=naive:return None
            return a.astimezone(UTC)
        except (ValueError,OverflowError):return None
    kr=convert('kordate','kortm','Asia/Seoul')
    ex=convert('ovsdate','trdtm','America/Chicago')
    if kr is None or ex is None:return None
    return int((kr-ex).total_seconds())

def clock_disagreement_boundary(frame, contract):
    """Diagnostic classification only; no timestamp correction or admission."""
    b=frame.get('body',{})
    if frame.get('header',{}).get('tr_cd')!='OVC' or str(b.get('symbol','')).strip()!=contract:
        return 'UNRESOLVED'
    try:
        kr=datetime.strptime(str(b['kordate'])+str(b['kortm']),'%Y%m%d%H%M%S').replace(tzinfo=ZoneInfo('Asia/Seoul')).astimezone(UTC)
        ex=datetime.strptime(str(b['ovsdate'])+str(b['trdtm']),'%Y%m%d%H%M%S').replace(tzinfo=ZoneInfo('America/Chicago')).astimezone(UTC)
        if kr==ex:return 'EXACT'
        return 'MINUTE_BOUNDARY_CROSSED' if kr.replace(second=0,microsecond=0)!=ex.replace(second=0,microsecond=0) else 'SAME_MINUTE_SKEW'
    except (KeyError,ValueError,TypeError):
        return 'UNRESOLVED'

def dual_clock(frame, contract, received_at):
    b=frame.get('body',{});h=frame.get('header',{})
    if h.get('tr_cd')!='OVC' or b.get('symbol','').strip()!=contract:
        raise ValueError('OVC_EXACT_CONTRACT_REQUIRED')
    def local(day,clock,zone):
        raw=str(b.get(day,''))+str(b.get(clock,''))
        if not re.fullmatch(r'\d{14}',raw):raise ValueError('OVC_DUAL_CLOCK_MISSING')
        naive=datetime.strptime(raw,'%Y%m%d%H%M%S');z=ZoneInfo(zone)
        a,c=naive.replace(tzinfo=z,fold=0),naive.replace(tzinfo=z,fold=1)
        if a.utcoffset()!=c.utcoffset():raise ValueError('OVC_DST_CLOCK_UNRESOLVED')
        t=a.astimezone(UTC)
        if t.astimezone(z).replace(tzinfo=None)!=naive:raise ValueError('OVC_NONEXISTENT_CLOCK')
        return t
    korea=local('kordate','kortm','Asia/Seoul')
    exchange=local('ovsdate','trdtm','America/Chicago')
    if korea!=exchange:raise ValueError('OVC_EXCHANGE_KOREA_CLOCK_DISAGREEMENT')
    received=stamp(received_at)
    if not 0<=(received-exchange).total_seconds()<=2:
        raise ValueError('OVC_DELAYED_OR_FUTURE')
    return exchange

def research_clock_assessment(frame, contract):
    """Classify dual-clock agreement for inference-only intake.

    A one-second difference within the same UTC minute may be tolerated by
    research consumers. This function does NOT return an attested timestamp,
    does NOT certify an OVC minute, and must not feed the primary observation
    or broker-order admission path.
    """
    delta=clock_disagreement_delta(frame, contract)
    boundary=clock_disagreement_boundary(frame, contract)
    if delta is None:
        return dict(research_usable=False, reason='OVC_CLOCK_UNRESOLVED',
                    provider_clock_verified=False, execution_permitted=False)
    acceptable=(abs(delta)<=1 and boundary in ('EXACT','SAME_MINUTE_SKEW'))
    return dict(research_usable=acceptable,
                reason=('OVC_RESEARCH_CLOCK_ACCEPTED' if acceptable
                        else 'OVC_RESEARCH_CLOCK_REJECTED'),
                clock_delta_seconds=delta, clock_boundary=boundary,
                provider_clock_verified=False, execution_permitted=False)


def validate_master(block, contract, received_at, now, *, require_entry_window=True):
    """Exact listed contract, not a continuous/front-month or inferred roll."""
    if not re.fullmatch(r'MNQ[HMUZ]\d{2}',contract):raise ValueError('EXACT_MNQ_REQUIRED')
    if str(block.get('Symbol','')).strip()!=contract or block.get('ExchCd')!='CME':
        raise ValueError('MNQ_CME_MASTER_MISMATCH')
    try:
        tick=Decimal(str(block.get('UntPrc','0')))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError('MNQ_MASTER_TICK_FORMAT_INVALID') from exc
    if tick!=Decimal('.25'):
        raise ValueError('MNQ_MASTER_TICK_MISMATCH')
    month={'H':3,'M':6,'U':9,'Z':12}[contract[3]]
    year=2000+int(contract[4:])
    # o3105 can omit listing-year/month metadata. An omitted field is
    # not evidence of a different contract; final trading date must still
    # independently match the requested exact expiry. Supplied metadata,
    # including partial metadata, is always checked and never overwritten.
    for field,expected in (('LstngYr',year),('LstngM',month)):
        raw=block.get(field)
        if raw is None or str(raw).strip()=='':
            continue
        value=str(raw).strip().upper()
        if field=='LstngM' and value in ('H','M','U','Z'):
            actual={'H':3,'M':6,'U':9,'Z':12}[value]
        else:
            try:
                actual=int(value)
            except (ValueError,TypeError) as exc:
                raise ValueError('MNQ_LISTED_EXPIRY_FORMAT_INVALID') from exc
        if actual!=expected:
            raise ValueError('MNQ_LISTED_EXPIRY_MISMATCH')
    try:
        expiry=datetime.strptime(str(block.get('FnlDlDt','')).strip(),'%Y%m%d').date()
    except (ValueError,TypeError) as exc:
        raise ValueError('MNQ_FINAL_TRADE_DATE_FORMAT_INVALID') from exc
    if (expiry.year,expiry.month)!=(year,month) or (require_entry_window and expiry<=stamp(now).date()+timedelta(days=1)):
        raise ValueError('MNQ_EXPIRY_OR_ROLL_REQUIRES_REVIEW')
    if not 0<=(stamp(now)-stamp(received_at)).total_seconds()<=300:
        raise ValueError('MNQ_MASTER_STALE')
    return {'contract':contract,'received_at':stamp(received_at).isoformat(),
            'final_trade_date':expiry.isoformat(),'tick_size':'.25',
            'policy':'EXACT_LISTED_CONTRACT_NO_CONTINUOUS_ROLL'}

def observation(candidate, master, *, master_received_at, now):
    if candidate.get('status')!='UNCERTIFIED_CANDIDATE':raise ValueError('COMPLETE_OVC_MINUTE_REQUIRED')
    contract=candidate['contract'];validate_master(master,contract,master_received_at,now)
    start,end=stamp(candidate['start_at']),stamp(candidate['end_at'])
    if end-start!=timedelta(minutes=1) or start.second or start.microsecond:
        raise ValueError('OVC_MINUTE_BOUNDARY_INVALID')
    if not 3<=(stamp(now)-end).total_seconds()<=60:raise ValueError('OVC_MINUTE_NOT_FRESH')
    n=candidate.get('messages')
    if type(n) is not int or n<=0 or candidate.get('dual_clock_checked_messages')!=n:
        raise ValueError('OVC_DUAL_CLOCK_CHECKS_INCOMPLETE')
    if (candidate.get('baseline_totq') is None or candidate.get('totq_delta')!=candidate['volume']
        or candidate.get('sum_trdq')!=candidate['volume']):
        raise ValueError('OVC_VOLUME_CONTINUITY_REQUIRED')
    # These flags mean the concrete policy above was checked, not official
    # certification of the chart's aggregation convention or market entitlement.
    return dict(kind='bar',contract=contract,source='LS_DEMO',start_at=start.isoformat(),
                received_at=stamp(now).isoformat(),completed=True,actual_contract=True,
                provider_clock_verified=True,roll_verified=True,
                **{k:candidate[k] for k in FIELDS})

class ObservationOutbox:
    """Same immutable body on retry, including receipt; never backdate history."""
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.db=sqlite3.connect(self.path,timeout=10)
        os.chmod(self.path,0o600)
        self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS ovc_outbox (id TEXT PRIMARY KEY, payload TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0)')
    def stage(self,row):
        key=row['contract']+':'+row['start_at']
        old=self.db.execute('SELECT payload FROM ovc_outbox WHERE id=?',(key,)).fetchone()
        if old:
            stored=json.loads(old[0])
            if any(stored[k]!=row[k] for k in ('contract','start_at',*FIELDS)):
                raise ValueError('OVC_SEALED_MINUTE_CONFLICT')
            return stored
        with self.db:self.db.execute('INSERT INTO ovc_outbox(id,payload) VALUES(?,?)',(key,json.dumps(row,sort_keys=True,allow_nan=False)))
        return row
    def pending(self):
        return [(k,json.loads(v)) for k,v in self.db.execute('SELECT id,payload FROM ovc_outbox WHERE delivered=0 ORDER BY id LIMIT 10')]
    def delivered(self,key):
        with self.db:self.db.execute('UPDATE ovc_outbox SET delivered=1 WHERE id=?',(key,))
    def close(self):self.db.close()
