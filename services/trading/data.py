"""Contract-aware offline data archive; never fetches accounts or places orders."""
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from zoneinfo import ZoneInfo
from .core import Bar

CONTRACT = re.compile(r'^MNQ[FGHJKMNQUVXZ][0-9]{2}$')
ROLES = {'ACTUAL_CME_CONTRACT_DELAYED_HISTORY', 'ACTUAL_CME_CONTRACT_REALTIME',
         'SYNTHETIC_TEST_ONLY', 'AUXILIARY_CONTINUOUS_MARKET_CONTEXT'}

def utc(value: str | datetime) -> datetime:
    t = datetime.fromisoformat(value.replace('Z', '+00:00')) if isinstance(value, str) else value
    if t.tzinfo is None or t.utcoffset() is None:
        raise ValueError('TIMEZONE_REQUIRED')
    return t.astimezone(timezone.utc)

def session_id(t: datetime) -> str:
    local = utc(t).astimezone(ZoneInfo('America/Chicago'))
    return (local.date() + timedelta(days=local.hour >= 17)).isoformat()

def regular_session_open(t: datetime, calendar_verified: bool = False, closed_dates=()) -> bool:
    """Weekly CME template only. Unknown holiday/early-close calendar blocks use."""
    if not calendar_verified:
        return False
    local = utc(t).astimezone(ZoneInfo('America/Chicago'))
    if session_id(t) in closed_dates:
        return False
    day, hour = local.weekday(), local.hour
    return not (day == 5 or (day == 6 and hour < 17) or (day == 4 and hour >= 16) or hour == 16)

@dataclass(frozen=True)
class DatasetIdentity:
    contract: str
    provider: str
    source_role: str
    interval_minutes: int
    retrieved_at_utc: str
    timestamp_basis: str = 'BAR_CLOSE_UTC'
    def __post_init__(self):
        if not CONTRACT.fullmatch(self.contract) or not self.provider or self.source_role not in ROLES:
            raise ValueError('INVALID_DATA_IDENTITY')
        if self.interval_minutes not in (1, 5) or self.timestamp_basis != 'BAR_CLOSE_UTC':
            raise ValueError('UNSUPPORTED_BAR_BASIS')
        utc(self.retrieved_at_utc)

@dataclass(frozen=True)
class MacroObservation:
    name: str
    value: float
    observation_at_utc: datetime
    published_at_utc: datetime
    available_at_utc: datetime
    revision: str
    pit_verified: bool = False
    def usable(self, as_of: datetime) -> bool:
        from math import isfinite
        times = [utc(t) for t in (self.observation_at_utc, self.published_at_utc, self.available_at_utc)]
        return (self.pit_verified and bool(self.revision) and isfinite(self.value)
                and times[0] <= times[1] <= times[2] <= utc(as_of))

def asof_macro(observations, as_of):
    latest = {}
    for item in sorted(observations, key=lambda o: utc(o.available_at_utc)):
        if item.usable(as_of):
            latest[item.name] = item
    return {k: v.value for k, v in latest.items()}

def audit_bars(bars, identity: DatasetIdentity) -> dict:
    if not bars:
        return {'status': 'NO_DATA', 'bar_count': 0, 'actual_mnq': False, 'profitability_validated': False}
    step = timedelta(minutes=identity.interval_minutes)
    gaps = []
    invalid = []
    for i, b in enumerate(bars):
        if b.close_time.second or b.close_time.microsecond or b.close_time.minute % identity.interval_minutes:
            invalid.append(i)
    if identity.source_role.startswith('ACTUAL_CME_CONTRACT'):
        for i,b in enumerate(bars):
            if any(abs(p/0.25-round(p/0.25))>1e-8 for p in (b.open,b.high,b.low,b.close)):
                invalid.append(i)
    duplicates = sum(b.close_time >= c.close_time for b, c in zip(bars, bars[1:]))
    for b, c in zip(bars, bars[1:]):
        if c.close_time - b.close_time > step:
            gaps.append({'after': b.close_time.isoformat(), 'before': c.close_time.isoformat(),
                         'missing_intervals': int((c.close_time-b.close_time)/step)-1,
                         'classification': 'SESSION_OR_MISSING_UNVERIFIED'})
    content = [[utc(b.close_time).isoformat(), b.open, b.high, b.low, b.close, b.volume] for b in bars]
    stable_identity = {k:v for k,v in asdict(identity).items() if k != 'retrieved_at_utc'}
    digest = sha256(json.dumps([stable_identity, content], sort_keys=True).encode()).hexdigest()
    return {'status': 'INVALID' if duplicates or invalid else 'AUDITED', 'bar_count': len(bars),
            'first_close_utc': utc(bars[0].close_time).isoformat(), 'last_close_utc': utc(bars[-1].close_time).isoformat(),
            'identity': asdict(identity), 'data_revision': digest, 'duplicate_or_unsorted': duplicates,
            'unaligned_rows': invalid, 'gaps': gaps,
            'actual_mnq': identity.source_role.startswith('ACTUAL_CME_CONTRACT'),
            'profitability_validated': False, 'calendar_verified': False}

def aggregate_1m(bars) -> list[Bar]:
    buckets = {}
    for b in bars:
        t = utc(b.close_time)
        if t.second or t.microsecond:
            raise ValueError('ONE_MINUTE_ALIGNMENT_REQUIRED')
        end = datetime.fromtimestamp(((int(t.timestamp())+299)//300)*300, timezone.utc)
        buckets.setdefault(end, []).append(b)
    result = []
    for end, group in sorted(buckets.items()):
        expected = [end-timedelta(minutes=i) for i in range(4, -1, -1)]
        if [utc(b.close_time) for b in group] == expected:
            result.append(Bar(end, group[0].open, max(b.high for b in group), min(b.low for b in group),
                              group[-1].close, sum(b.volume for b in group)))
    return result

class BarArchive:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.execute('CREATE TABLE IF NOT EXISTS bars(contract TEXT,provider TEXT,role TEXT,interval INTEGER,t TEXT,row TEXT,PRIMARY KEY(contract,provider,role,interval,t))')
    def append(self, bars, identity):
        audit = audit_bars(bars, identity)
        if audit['status'] != 'AUDITED':
            raise ValueError('INVALID_HISTORY')
        with sqlite3.connect(self.path) as db:
            for b in bars:
                key = (identity.contract, identity.provider, identity.source_role, identity.interval_minutes, utc(b.close_time).isoformat())
                row = json.dumps([b.open, b.high, b.low, b.close, b.volume])
                prev = db.execute('SELECT row FROM bars WHERE contract=? AND provider=? AND role=? AND interval=? AND t=?', key).fetchone()
                if prev and prev[0] != row:
                    raise ValueError('CONFLICTING_BAR_REVISION')
                db.execute('INSERT OR IGNORE INTO bars VALUES(?,?,?,?,?,?)', (*key, row))
        return audit
    def read(self, identity):
        with sqlite3.connect(self.path) as db:
            rows = db.execute('SELECT t,row FROM bars WHERE contract=? AND provider=? AND role=? AND interval=? ORDER BY t',
                              (identity.contract, identity.provider, identity.source_role, identity.interval_minutes))
            return [Bar(utc(t), *json.loads(row)) for t, row in rows]

def load_dataset(path):
    value = json.loads(Path(path).read_text(encoding='utf-8'))
    identity = DatasetIdentity(**value['identity'])
    bars = [Bar(utc(row['close_time']), *[row[k] for k in ('open','high','low','close')], row.get('volume',0)) for row in value['bars']]
    audit = audit_bars(bars, identity)
    if audit['status'] != 'AUDITED':
        raise ValueError('INVALID_HISTORY')
    return identity, bars, audit

@dataclass(frozen=True)
class ContractLifecycle:
    contract: str
    last_trade_at_utc: datetime
    master_verified_at_utc: datetime
    spec_verified: bool = False
    exchange: str = 'UNVERIFIED'
    tick_size: float = 0.25
    point_value_usd: float = 2.0
    margin_usd: float | None = None
    def entry_blockers(self, now: datetime) -> tuple[str,...]:
        from math import isfinite
        blockers=[]
        if not CONTRACT.fullmatch(self.contract) or self.exchange!='CME' or not self.spec_verified:
            blockers.append('CONTRACT_MASTER_NOT_VERIFIED')
        if utc(now)>=utc(self.last_trade_at_utc)-timedelta(days=1):
            blockers.append('EXPIRY_OR_ROLL_REVIEW_REQUIRED')
        age=(utc(now)-utc(self.master_verified_at_utc)).total_seconds()
        if age<0 or age>86400:blockers.append('CONTRACT_MASTER_STALE')
        if self.tick_size!=0.25 or self.point_value_usd!=2.0:
            blockers.append('MNQ_SPEC_MISMATCH')
        if self.margin_usd is None or not isfinite(self.margin_usd) or self.margin_usd<=0:
            blockers.append('MARGIN_NOT_VERIFIED')
        return tuple(blockers)
