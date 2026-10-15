"""Independent E0-based loss state; immutable initial equity, no date/news override."""
from dataclasses import dataclass,asdict
from math import isfinite
from .policy import finite

@dataclass
class AccountRisk:
    initial_equity:float
    state:str='NORMAL'
    soft_latched:bool=False
    hard_latched:bool=False
    consecutive_stops:int=0
    pause_generation:int=0
    last_equity:float|None=None
    # RESEARCH tuning; never changes the user-defined -6/-10 boundaries.
    def __post_init__(self):
        if not finite(self.initial_equity) or self.initial_equity<=0:raise ValueError('INVALID_IMMUTABLE_E0')
    def __setattr__(self,name,value):
        if name=='initial_equity' and 'initial_equity' in self.__dict__:raise AttributeError('IMMUTABLE_INITIAL_EQUITY')
        object.__setattr__(self,name,value)
    def mark(self,equity):
        if not finite(equity) or equity<=0:
            self.state='HARD_LOCKOUT';self.hard_latched=True;return self.state
        self.last_equity=equity
        if self.hard_latched or equity<=self.initial_equity*.90:
            self.hard_latched=True;self.state='HARD_LOCKOUT'
        elif self.soft_latched or equity<=self.initial_equity*.94:
            if not self.soft_latched:self.pause_generation+=1
            self.soft_latched=True;self.state='SOFT_PAUSE'
        elif self.consecutive_stops>=3 or self.state=='PAUSED':self.state='PAUSED'
        elif self.consecutive_stops>=2 or self.state=='REDUCED':self.state='REDUCED'
        else:self.state='NORMAL'
        return self.state
    def closed(self,reason):
        self.consecutive_stops=self.consecutive_stops+1 if 'STOP' in reason else 0
    def conditional_resume(self,proof):
        # An explicit, preregistered FAKE-only recovery action; never an activation.
        keys=('policy_reviewed','reconciled','cooldown_elapsed','full_cplus_after_pause','independent_new_signal','limited_budget')
        if self.hard_latched or self.last_equity is None or self.last_equity<self.initial_equity*.95:return False
        if proof.get('scope')!='FAKE_PAPER' or not all(proof.get(k) is True for k in keys):return False
        if proof.get('pause_generation')!=self.pause_generation or not proof.get('evidence_hash'):return False
        if self.state not in ('SOFT_PAUSE','PAUSED'):return False
        self.soft_latched=False;self.state='REDUCED';self.consecutive_stops=0
        return True
    def to_dict(self):return asdict(self)
