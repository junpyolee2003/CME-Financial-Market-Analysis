"""D1/D2 future interfaces only; no learned financial NLP or trading probability."""
from dataclasses import dataclass
import math
from ..contract import timestamp

@dataclass(frozen=True)
class NumericEvidence:
    field:str
    value:float|None
    unit:str
    text_start:int
    text_end:int
    text_source:str # HEADLINE, TELEGRAM_BODY or PERMITTED_ARTICLE

@dataclass(frozen=True)
class ContextExtraction:
    headline:str
    telegram_body:str|None
    permitted_article:str|None
    published_at:str
    received_at:str|None
    corrected_at:str|None
    extractor_version:str
    body_hash:str
    headline_direction:float|None=None
    guidance_direction:float|None=None
    rumor:bool|None=None
    source_reliability:float|None=None
    evidence:tuple=()
    def __post_init__(self):
        for v in (self.headline_direction,self.guidance_direction):
            if v is not None and (type(v) not in (float,int) or not math.isfinite(v) or not -1<=v<=1):raise ValueError('FINITE_DIRECTION_OR_MISSING')
        if self.source_reliability is not None and (type(self.source_reliability) not in (float,int) or not 0<=self.source_reliability<=1):raise ValueError('RELIABILITY_NOT_PROBABILITY')
        for e in self.evidence:
            if e.value is not None and (type(e.value) not in (float,int) or not math.isfinite(e.value)):raise ValueError('FINITE_EVIDENCE_OR_MISSING')
    def at(self,asof):
        now=timestamp(asof)
        if not self.received_at or max(timestamp(self.published_at),timestamp(self.received_at),timestamp(self.corrected_at or self.published_at))>now:return {'state':'UNCERTAIN','decision':'NO_TRADE','reason':'NEWS_UNAVAILABLE'}
        from .portable import core_digest
        import hashlib
        body=self.telegram_body
        if not body or hashlib.sha256(body.encode()).hexdigest()!=self.body_hash:raise ValueError('NEWS_BODY_HASH_REQUIRED')
        for e in self.evidence:
            text={'HEADLINE':self.headline,'TELEGRAM_BODY':body,'PERMITTED_ARTICLE':self.permitted_article}.get(e.text_source)
            if text is None or not 0<=e.text_start<e.text_end<=len(text):raise ValueError('EXTRACTION_EVIDENCE_SPAN_REQUIRED')
        conflict=self.headline_direction is not None and self.guidance_direction is not None and self.headline_direction*self.guidance_direction<0
        return {'state':'UNCERTAIN' if conflict or self.rumor is not False else 'INITIAL_SHOCK','decision':'NO_TRADE',
            'reason':'CONTEXT_CONFLICT' if conflict else 'UNVALIDATED_EXTRACTION','extractor_version':self.extractor_version,
            'extraction_hash':core_digest(self.__dict__ | {'evidence':[e.__dict__ for e in self.evidence]}),'probability':None}

@dataclass(frozen=True)
class EventClock:
    event_id:str
    published_at:str
    received_at:str|None
    state:str='NORMAL'
    version:str='core.event_clock.v1'
    def transition(self,asof,observed_state):
        allowed={'NORMAL':{'INITIAL_SHOCK','UNCERTAIN'},'INITIAL_SHOCK':{'REVERSION','CONFIRMED_SHIFT','UNCERTAIN'},
            'REVERSION':{'UNCERTAIN'},'CONFIRMED_SHIFT':{'UNCERTAIN'},'UNCERTAIN':{'INITIAL_SHOCK','UNCERTAIN'}}
        if not self.received_at or max(timestamp(self.published_at),timestamp(self.received_at))>timestamp(asof):return 'UNCERTAIN'
        if observed_state not in allowed.get(self.state,set()):raise ValueError('INVALID_EVENT_TRANSITION')
        return observed_state

# Outcomes are stored outside inference schema; never usable as input evidence.
EVENT_LABEL_HORIZONS=(1,5,15,30,60)
