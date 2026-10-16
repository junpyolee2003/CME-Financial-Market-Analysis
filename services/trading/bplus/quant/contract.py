"""Numeric data dictionary and bitemporal snapshots; missing is never neutral."""
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import math
from ..validation import content_hash
VERSION = 'bplus.numeric.v1'
GROUPS = ('technical', 'macro', 'news')

def timestamp(value):
    if not isinstance(value, str): raise ValueError('UTC_TIMESTAMP_REQUIRED')
    t = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if t.tzinfo is None: raise ValueError('TIMEZONE_REQUIRED')
    return t.astimezone(timezone.utc)

def number(value):
    return type(value) in (int, float) and math.isfinite(value)

# Explicit units; transforms supply their version, never fit on the full dataset.
DICTIONARY = {}
def define(name, group, unit, ttl):
    DICTIONARY[name] = {'group': group, 'unit': unit, 'max_age_seconds': ttl, 'version': VERSION}
for frame, ttl in [('5m', 900), ('15m', 1800), ('1h', 7200), ('1d', 345600)]:
    for name, unit in [('return1','fraction'), ('realized_vol20','fraction'), ('atr14','points'),
                       ('bb_position','ratio'), ('bb_width','fraction'), ('macd_atr','ratio'), ('volume_ratio20','ratio')]:
        define(frame+'.'+name, 'technical', unit, ttl)
    for period in (20,50,100,200):
        define(f'{frame}.ma{period}_distance_atr','technical','ratio',ttl)
        define(f'{frame}.ma{period}_slope_atr','technical','ratio',ttl)
    for ratio in ('0.236','0.382','0.5','0.618','0.786'):
        define(frame+'.fib'+ratio+'_distance_atr','technical','ratio',ttl)
    for kind in ('HIGH','LOW'): define(frame+'.trend_'+kind+'_distance_atr','technical','ratio',ttl)
for name in ('real_yield','treasury2y','treasury10y','curve10y2y','dxy','vix','vxn','gold','silver','wti','ng',
             'cpi_surprise','pce_surprise','employment_surprise','fomc_surprise','eps_surprise','revenue_surprise',
             'guidance_change','ai_capex_change','nq_company_weight','liquidity','credit_spread'):
    define(name,'macro','source_declared',3456000 if 'surprise' in name else 345600)
for name in ('relevance','magnitude','direction_score','uncertainty','source_reliability','duplicate_fraction',
             'freshness_seconds','observed_nq_return','rumor','event_count'):
    define('news.'+name,'news','fraction' if name=='observed_nq_return' else 'score_or_count',86400)
EVENT_TYPES = ('MACRO','EARNINGS','GUIDANCE','AI_CAPEX','POLICY','ELECTION','GEOPOLITICS','OTHER')
for name in EVENT_TYPES: define('news.type_'+name,'news','indicator',86400)
for horizon in (30,90):
    define(f'events{horizon}.known_count','news','count',86400)
    define(f'events{horizon}.scenario_dispersion','news','source_declared',86400)

@dataclass(frozen=True)
class Cell:
    name: str
    value: float | None
    observed_at: str
    published_at: str
    received_at: str | None
    available_at: str
    source: str
    source_hash: str
    transform_version: str
    revision: str
    unit: str
    role: str = 'UNVERIFIED'
    corrected_at: str | None = None
    # Measured historical receipt != retrospective public-release estimate.
    availability_basis: str = 'MEASURED_RECEIPT'
    evidence_json: str | None = None
    def __post_init__(self):
        if self.name not in DICTIONARY: raise ValueError('UNKNOWN_FEATURE')
        if self.unit != DICTIONARY[self.name]['unit']: raise ValueError('FEATURE_UNIT_MISMATCH')
        if self.value is not None and not number(self.value): raise ValueError('FINITE_NUMERIC_FEATURE_REQUIRED')
        for t in (self.observed_at,self.published_at,self.available_at): timestamp(t)
        if self.received_at is not None: timestamp(self.received_at)
        if self.corrected_at: timestamp(self.corrected_at)
        if self.role not in ('VERIFIED_PIT','SYNTHETIC_QA_ONLY','CONDITIONAL','UNVERIFIED'): raise ValueError('UNKNOWN_SOURCE_ROLE')
        if len(self.source_hash)!=64 or not all(c in '0123456789abcdef' for c in self.source_hash): raise ValueError('SOURCE_SHA256_REQUIRED')
        if not all((self.source,self.transform_version,self.revision)): raise ValueError('SOURCE_VERSION_REQUIRED')
        earliest=max(timestamp(self.published_at),timestamp(self.received_at or self.published_at),timestamp(self.corrected_at or self.published_at))
        if timestamp(self.available_at)<earliest: raise ValueError('AVAILABILITY_PRECEDES_PUBLICATION_OR_RECEIPT')

def snapshot(cells, decision_time, names=None):
    """Latest observation, THEN latest available revision. Old-period revisions cannot displace newer periods."""
    now=timestamp(decision_time); names=sorted(DICTIONARY if names is None else names)
    if not set(names)<=DICTIONARY.keys(): raise ValueError('UNKNOWN_FEATURE')
    values={}; provenance={}; missing={}; eligible=True
    for name in names:
        available=[]; reason='NO_ASOF_DATA'
        for cell in cells:
            if cell.name!=name: continue
            if cell.received_at is None: reason='UNKNOWN_RECEIPT'; continue
            if cell.availability_basis!='MEASURED_RECEIPT': reason='ESTIMATED_AVAILABILITY'; continue
            if max(timestamp(cell.available_at),timestamp(cell.observed_at))>now: continue
            if (now-timestamp(cell.observed_at)).total_seconds()>DICTIONARY[name]['max_age_seconds']:
                reason='STALE_OBSERVATION'; continue
            available.append(cell)
        if available:
            key=lambda c:(timestamp(c.observed_at),timestamp(c.available_at))
            rank=max(key(c) for c in available); candidates=[c for c in available if key(c)==rank]
            # Conflicting source/vintage at identical as-of rank is quarantined, not arbitrary tie-breaking.
            if len({content_hash(asdict(c)) for c in candidates})>1: reason='CONFLICTING_ASOF_RECORDS'
            else:
                cell=candidates[0];values[name]=cell.value;provenance[name]=asdict(cell)
                if cell.value is None: missing[name]='SOURCE_MISSING';eligible=False
                if cell.role!='VERIFIED_PIT': eligible=False
                continue
        values[name]=None;missing[name]=reason;eligible=False
    data={'version':VERSION,'decision_time_utc':now.isoformat(),'values':values,
          'missing_mask':{n:values[n] is None for n in names},'missing_reasons':missing,'provenance':provenance,
          'all_requested_features_pit_verified':eligible,'execution_permitted':False}
    return {**data,'feature_vector_hash':content_hash(data)}
