"""Evidence gates and write-once holdout, never automatic strategy promotion."""
from dataclasses import dataclass,asdict,replace
from statistics import mean
from math import sqrt,isfinite
import json,hashlib,sqlite3
from ..research import walk_forward_splits


def content_hash(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def performance(net_returns):
    if not net_returns or not all(isfinite(x) and x>-1 for x in net_returns):raise ValueError('VALID_NET_RETURNS_REQUIRED')
    equity=peak=1.;mdd=0.
    for r in net_returns:
        equity*=1+r;peak=max(peak,equity);mdd=max(mdd,1-equity/peak)
    losses=sorted(net_returns)[:max(1,__import__('math').ceil(len(net_returns)*.05))]
    return {'net_compounded_return':equity-1,'mdd_fraction':mdd,'cvar95_loss_fraction':max(0,-mean(losses)),
            'trade_count':len(net_returns),'fees_already_included':True}


def gates(evidence,expanded=False):
    """Thresholds are preregistered research proposals, NOT operator approvals."""
    e=evidence;required=('data_hash','parameter_hash','preregistration_hash','holdout_hash')
    g={'G0':'PASS' if e.get('stage1_approved') is True and e.get('actual_contract_data') is True and e.get('pit_verified') is True and e.get('calendar_roll_verified') is True else 'BLOCKED'}
    g['G1']='PASS' if all(e.get(k) is True for k in ('causal_logic','risk_reconciliation','restart_idempotency','exit_priority')) else 'FAIL'
    threshold=200 if expanded else 100;blocks=8 if expanded else 5;events=30 if expanded else 20
    declared=e.get('preregistered_before_holdout') is True and all(isinstance(e.get(k),str) and len(e[k])==64 for k in required)
    g['G2']='PASS' if declared and e.get('oos_trades',0)>=threshold and e.get('independent_blocks',0)>=blocks and all(e.get(k) is True for k in ('purge_embargo_verified','untouched_holdout','multiple_testing_adjusted','baseline_improved')) else 'INSUFFICIENT_EVIDENCE'
    g['G3']='PASS' if e.get('net_lcb_r',-1)>0 and 0<=e.get('mdd_fraction',1)<.06 and 0<=e.get('cvar_loss_r',999)<2 and e.get('cost_stress_passed') is True else 'FAIL'
    stress=('CPI','FOMC','EMPLOYMENT','EARNINGS','ELECTION','GAP','SLIPPAGE','API_FAILURE','POSITION_MISMATCH','SHOCK_REVERSION')
    g['G4']='PASS' if e.get('independent_events',0)>=events and all(e.get('stress',{}).get(k) is True for k in stress) else 'INSUFFICIENT_EVIDENCE'
    g['G5']='PASS' if all(e.get(k) is True for k in ('shadow_time_ordered','fake_fill_risk_parity','recovery_verified','immutable_release_bundle')) else 'INSUFFICIENT_EVIDENCE'
    return {'gates':g,'status':'REVIEW_ELIGIBLE_NOT_APPROVED' if all(v=='PASS' for v in g.values()) else 'INSUFFICIENT_EVIDENCE',
            'expanded':expanded,'thresholds_are_research_proposals':True,'execution_permitted':False}

@dataclass(frozen=True)
class Release:
    strategy_id:str
    version:str
    family:str
    release_status:str='RESEARCH'
    operating_status:str='NORMAL'
    approval_scope:str='UNAPPROVED'
    evidence_hash:str=''
    gates:tuple=()
    degradation_count:int=0
    def reviewed(self,evidence,*,reviewer_attestation,scope='REAL_DATA_REVIEWED'):
        result=gates(evidence)
        if result['status']!='REVIEW_ELIGIBLE_NOT_APPROVED' or scope!='REAL_DATA_REVIEWED' or len(reviewer_attestation)!=64:raise ValueError('REVIEWED_RELEASE_EVIDENCE_REQUIRED')
        if self.release_status not in ('RESEARCH','SHADOW'):raise ValueError('IMMUTABLE_APPROVED_VERSION')
        return replace(self,release_status='APPROVED',approval_scope=scope,evidence_hash=content_hash(evidence),gates=tuple(result['gates'].items()))
    def degraded(self,*,structural_failure=False,metric_breach=False):
        if self.operating_status=='RETIRED':return self
        if structural_failure:return replace(self,operating_status='RETIRED',release_status='RETIRED')
        if not metric_breach:return self
        statuses=('NORMAL','REDUCED','PAUSED','RETIRED');n=min(3,statuses.index(self.operating_status)+1)
        return replace(self,operating_status=statuses[n],release_status='RETIRED' if n==3 else self.release_status,degradation_count=self.degradation_count+1)
    def recover(self,reviewed_evidence_hash):
        if self.operating_status=='RETIRED' or len(reviewed_evidence_hash)!=64:raise ValueError('RECOVERY_REVIEW_REQUIRED')
        return replace(self,operating_status='REDUCED')

class HoldoutLedger:
    def __init__(self,path):
        self.path=str(path)
        with sqlite3.connect(self.path) as db:
            db.execute('CREATE TABLE IF NOT EXISTS holdouts(dataset_hash TEXT PRIMARY KEY, plan_hash TEXT, receipt_hash TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS holdout_plans(dataset_hash TEXT PRIMARY KEY, plan_hash TEXT)')
    def register(self,dataset_hash,plan_hash):
        if any(len(x)!=64 for x in (dataset_hash,plan_hash)):raise ValueError('PREREGISTRATION_HASH_REQUIRED')
        with sqlite3.connect(self.path) as db:
            old=db.execute('SELECT plan_hash FROM holdout_plans WHERE dataset_hash=?',(dataset_hash,)).fetchone()
            if old and old[0]!=plan_hash:raise ValueError('PREREGISTERED_PLAN_IS_IMMUTABLE')
            db.execute('INSERT OR IGNORE INTO holdout_plans VALUES(?,?)',(dataset_hash,plan_hash))
    def consume(self,dataset_hash,plan_hash,result_hash):
        if any(len(x)!=64 for x in (dataset_hash,plan_hash,result_hash)):raise ValueError('HOLDOUT_HASH_REQUIRED')
        with sqlite3.connect(self.path) as db:
            plan=db.execute('SELECT plan_hash FROM holdout_plans WHERE dataset_hash=?',(dataset_hash,)).fetchone()
            if not plan:raise ValueError('REGISTER_PLAN_BEFORE_HOLDOUT')
            if plan[0]!=plan_hash:
                if db.execute('SELECT 1 FROM holdouts WHERE dataset_hash=?',(dataset_hash,)).fetchone():raise ValueError('HOLDOUT_ALREADY_CONSUMED_NEW_DATA_REQUIRED')
                raise ValueError('PREREGISTERED_PLAN_MISMATCH')
            try:db.execute('INSERT INTO holdouts VALUES(?,?,?)',(dataset_hash,plan_hash,result_hash))
            except sqlite3.IntegrityError:raise ValueError('HOLDOUT_ALREADY_CONSUMED_NEW_DATA_REQUIRED') from None
