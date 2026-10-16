"""Typed extraction boundary. No free text/LLM order instructions or invented scores."""
from dataclasses import dataclass, asdict
import json
from datetime import timedelta
from .contract import Cell, DICTIONARY, EVENT_TYPES, number, timestamp
from ..validation import content_hash

@dataclass(frozen=True)
class NewsFact:
    event_id: str                 # canonical underlying event, supplied by versioned resolver
    article_hash: str
    source: str
    published_at: str
    received_at: str | None
    extractor_version: str
    resolver_version: str
    event_type: str
    revision: int = 0
    corrected_at: str | None = None
    relevance: float | None = None
    magnitude: float | None = None
    direction_score: float | None = None  # extraction feature, NOT market probability/reaction
    uncertainty: float | None = None
    source_reliability: float | None = None
    rumor: int | None = None
    role: str = 'UNVERIFIED'
    def __post_init__(self):
        if not all((self.event_id,self.extractor_version,self.resolver_version,self.source)) or len(self.article_hash)!=64: raise ValueError('EXTRACTION_PROVENANCE_REQUIRED')
        if self.event_type not in EVENT_TYPES or type(self.revision) is not int or self.revision<0: raise ValueError('INVALID_EVENT_TYPE_OR_REVISION')
        for name in ('relevance','magnitude','direction_score','uncertainty','source_reliability'):
            value=getattr(self,name)
            if value is not None and (not number(value) or not (-1 if name=='direction_score' else 0)<=value<=1): raise ValueError('EXTRACTION_VALUE_OUT_OF_RANGE')
        if self.rumor is not None and (type(self.rumor) is not int or self.rumor not in (0,1)): raise ValueError('RUMOR_INDICATOR_REQUIRED')
        timestamp(self.published_at)
        if self.received_at: timestamp(self.received_at)
        if self.corrected_at: timestamp(self.corrected_at)
        if self.revision>0 and self.corrected_at is None: raise ValueError('CORRECTION_TIME_REQUIRED')

def news_cells(facts, asof):
    now=timestamp(asof);visible={}; rejected=[]
    for f in facts:
        if f.received_at is None: rejected.append({'event_id':f.event_id,'reason':'UNKNOWN_RECEIPT'});continue
        at=max(timestamp(f.published_at),timestamp(f.received_at),timestamp(f.corrected_at or f.published_at))
        if at>now or now-timestamp(f.published_at)>timedelta(days=1): continue
        visible.setdefault(f.event_id,[]).append(f)
    selected=[];dedup={}
    for event_id, articles in sorted(visible.items()):
        rev=max(f.revision for f in articles); latest=[f for f in articles if f.revision==rev]
        fields=('event_type','relevance','magnitude','direction_score','uncertainty','source_reliability','rumor','extractor_version','resolver_version')
        if len({content_hash({n:getattr(f,n) for n in fields}) for f in latest})!=1:
            rejected.append({'event_id':event_id,'reason':'CONFLICTING_EXTRACTIONS'});continue
        # Earliest actually received copy represents event; retransmissions don't boost confidence.
        f=min(latest,key=lambda f:(max(timestamp(f.received_at),timestamp(f.published_at),timestamp(f.corrected_at or f.published_at)),f.article_hash))
        selected.append(f);dedup[event_id]=len({a.article_hash for a in articles})
    cells=[]
    if selected:
        t=max(max(timestamp(f.published_at),timestamp(f.received_at),timestamp(f.corrected_at or f.published_at)) for f in selected).isoformat()
        source_hash=content_hash([asdict(f) for f in selected]); role='VERIFIED_PIT' if all(f.role=='VERIFIED_PIT' for f in selected) else ('SYNTHETIC_QA_ONLY' if all(f.role=='SYNTHETIC_QA_ONLY' for f in selected) else 'UNVERIFIED')
        vals={}
        for name in ('relevance','magnitude','direction_score','uncertainty','source_reliability','rumor'):
            v=[getattr(f,name) for f in selected]; vals[name]=sum(v)/len(v) if all(x is not None for x in v) else None
        vals.update(event_count=len(selected),duplicate_fraction=1-len(selected)/sum(dedup.values()),
                    freshness_seconds=sum((now-timestamp(f.published_at)).total_seconds() for f in selected)/len(selected))
        vals.update({'type_'+kind:sum(f.event_type==kind for f in selected)/len(selected) for kind in EVENT_TYPES})
        for name,value in vals.items():
            n='news.'+name
            cells.append(Cell(n,value,t,t,t,t,'CANONICAL_EVENT_EXTRACTOR',source_hash,'news.vector.v1','1',DICTIONARY[n]['unit'],role,
                              evidence_json=json.dumps([asdict(f) for f in selected],sort_keys=True)))
    return cells,{'events':[f.event_id for f in selected],'copies_by_event':dedup,'rejected':rejected,
                  'score_is_probability':False,'market_reaction_is_separate':True,
                  'extractor_evidence':[asdict(f) for f in selected]}

def surprise_cell(name, *, actual, consensus, consensus_published_at, consensus_received_at,
                  published_at, received_at, source_hash, source, observed_at, revision='1',role='UNVERIFIED',corrected_at=None):
    """Raw same-unit surprise; train-only scaling occurs in the ML transform."""
    if name not in ('cpi_surprise','pce_surprise','employment_surprise','fomc_surprise','eps_surprise','revenue_surprise'): raise ValueError('SURPRISE_FEATURE_REQUIRED')
    if consensus_received_at is None or max(timestamp(consensus_published_at),timestamp(consensus_received_at))>=timestamp(published_at): raise ValueError('CONSENSUS_NOT_KNOWN_BEFORE_RELEASE')
    if not number(actual) or not number(consensus): raise ValueError('REAL_ACTUAL_AND_CONSENSUS_REQUIRED')
    at=max(timestamp(published_at),timestamp(received_at or published_at),timestamp(corrected_at or published_at)).isoformat()
    evidence={'actual':actual,'consensus':consensus,'consensus_published_at':consensus_published_at,'consensus_received_at':consensus_received_at,'actual_source_hash':source_hash}
    return Cell(name,actual-consensus,observed_at,published_at,received_at,at,source,content_hash(evidence),'raw_surprise.v1',revision,DICTIONARY[name]['unit'],role,corrected_at,
                evidence_json=json.dumps(evidence,sort_keys=True))

@dataclass(frozen=True)
class ScheduledScenario:
    event_id:str
    scheduled_at:str
    known_at:str
    received_at:str | None
    source_hash:str
    dispersion:float | None = None
    role:str = 'UNVERIFIED'

def scenario_cells(events,asof):
    now=timestamp(asof);result=[]
    for days in (30,90):
        known=[e for e in events if e.received_at is not None and max(timestamp(e.known_at),timestamp(e.received_at))<=now and now<timestamp(e.scheduled_at)<=now+timedelta(days=days)]
        if not known:continue  # Empty provider coverage != a verified zero-risk calendar.
        if any(len(e.source_hash)!=64 or (e.dispersion is not None and (not number(e.dispersion) or e.dispersion<0)) for e in known): raise ValueError('INVALID_SCENARIO')
        t=max(max(timestamp(e.known_at),timestamp(e.received_at)) for e in known).isoformat()
        role='VERIFIED_PIT' if all(e.role=='VERIFIED_PIT' for e in known) else 'UNVERIFIED'
        for suffix,value in [('known_count',len(known)),('scenario_dispersion',sum(e.dispersion for e in known)/len(known) if all(e.dispersion is not None for e in known) else None)]:
            name=f'events{days}.'+suffix
            result.append(Cell(name,value,t,t,t,t,'SCHEDULE_KNOWN_AT',content_hash([asdict(e) for e in known]),'scenario.v1','1',DICTIONARY[name]['unit'],role))
    return result
