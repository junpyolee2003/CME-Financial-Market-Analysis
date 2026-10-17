"""Versioned artifact and causal feature adapters; existing JSON inference only."""
from dataclasses import asdict
from datetime import timedelta
import json
import math
from pathlib import Path
from ..quant.core_ml.portable import core_predict, core_digest
from ..w2.portable import technical_completed, cfa_completed
from ..quant.contract import timestamp


class JSONModel:
    def __init__(self, artifact):
        if isinstance(artifact,(str,Path)):
            p=Path(artifact)
            if p.is_symlink() or not p.is_file() or p.stat().st_size>8*1024*1024:
                raise ValueError('BOUNDED_MODEL_ARTIFACT_REQUIRED')
            artifact=json.loads(p.read_text())
        self.bundle=json.loads(json.dumps(artifact,allow_nan=False))
        b=self.bundle
        if b.get('scope')!='EXPLORATORY_RETROSPECTIVE' or b.get('release_status')!='RESEARCH' or b.get('execution_permitted') is not False:
            raise ValueError('RESEARCH_ARTIFACT_REQUIRED')
        if core_digest({k:v for k,v in b.items() if k!='model_hash'})!=b.get('model_hash'):
            raise ValueError('MODEL_HASH_MISMATCH')
        if b['feature_version'] not in ('bplus.retrospective.v1','bplus.r1.cfa.v1'):
            raise ValueError('UNSUPPORTED_FEATURE_ADAPTER_VERSION')
        tr=b['transform'];n=len(tr['names'])
        if not n or len(set(tr['names']))!=n or any(len(tr[k])!=n for k in ('median','lower','upper','mean','scale')):
            raise ValueError('MODEL_FEATURE_ORDER_INVALID')
        if any(type(v) not in (int,float) or not math.isfinite(v) for k in ('median','lower','upper','mean','scale') for v in tr[k]):
            raise ValueError('INVALID_MODEL_TRANSFORM')
        if any(v<=0 for v in tr['scale']):raise ValueError('INVALID_MODEL_SCALE')

    @property
    def version(self):return self.bundle['model_hash']

    def features(self, history, *, contract, decision_at, received_at, external=None):
        """Original technical/CFA formulas, exact model order, fixed train medians."""
        now=timestamp(decision_at);received=timestamp(received_at)
        if not history or history[-1].close_time>received or received>now:
            raise ValueError('FEATURE_CLOCK_INVERSION')
        wire=[{**asdict(b),'decision_time_utc':b.close_time.isoformat(),'contract':contract,
            'segment_id':0,'complete':True} for b in history]
        values=technical_completed(wire,'5m',5)
        if len(wire)>=22:values.update(cfa_completed(wire))
        groups={}
        for b in history:
            end=b.close_time.replace(minute=b.close_time.minute//15*15,second=0,microsecond=0)
            if b.close_time>end:end+=timedelta(minutes=15)
            groups.setdefault(end,[]).append(b)
        context=[]
        for end,g in sorted(groups.items()):
            if len(g)==3 and g[0].close_time==end-timedelta(minutes=10) and g[-1].close_time==end:
                context.append({'decision_time_utc':end.isoformat(),'contract':contract,'segment_id':0,'complete':True,
                    'open':g[0].open,'high':max(b.high for b in g),'low':min(b.low for b in g),'close':g[-1].close,'volume':sum(b.volume for b in g)})
        values.update(technical_completed(context,'15m',15))
        names=self.bundle['transform']['names'];selected={n:values.get(n) for n in names};provenance={};missing={}
        source_hash=core_digest([{**asdict(b),'close_time':b.close_time.isoformat()} for b in history])
        for n in names:
            if selected[n] is not None:
                observed=context[-1]['decision_time_utc'] if n.startswith('15m.') else history[-1].close_time.isoformat()
                provenance[n]={'role':'RETROSPECTIVE_NOT_PIT_VERIFIED','observation_time':observed,
                    'received_at':received_at,'available_at':decision_at,'source_hash':source_hash,
                    'availability_basis':'DERIVED_AT_DECISION_FROM_COMPLETED_HISTORY','transform_version':self.bundle['feature_version']}
            elif n in (external or {}):
                p=external[n]
                if not timestamp(p['observed_at'])<=timestamp(p['received_at'])<=timestamp(p['available_at'])<=now:
                    raise ValueError('FUTURE_EXTERNAL_FEATURE')
                v=p['value']
                if type(v) not in (int,float) or not math.isfinite(v):raise ValueError('FINITE_FEATURE_REQUIRED')
                selected[n]=v;provenance[n]={'role':'RETROSPECTIVE_NOT_PIT_VERIFIED','observation_time':p['observed_at'],
                    'received_at':p['received_at'],'available_at':p['available_at'],'source_hash':p['source_hash'],'availability_basis':'MEASURED_RECEIPT'}
            else:missing[n]='SOURCE_MISSING_OR_WARMUP_FIXED_TRAIN_MEDIAN'
        snapshot={'version':self.bundle['feature_version'],'scope':'EXPLORATORY_RETROSPECTIVE',
            'decision_time_utc':decision_at,'values':selected,'missing_mask':{n:selected[n] is None for n in names},
            'missing_reasons':missing,'provenance':provenance,'execution_permitted':False}
        snapshot['feature_vector_hash']=core_digest(snapshot)
        return snapshot

    def predict(self, history, **kwargs):
        features=self.features(history,**kwargs)
        if all(features['missing_mask'].values()):raise ValueError('NO_OBSERVED_MODEL_FEATURES')
        # Strict path: no retrospective-backfill clock exception is requested.
        forecast=core_predict(self.bundle,features)
        return {'status':'INFERRED','used':True,'model_version':self.version,'features':features,
            'forecast':forecast,'performance_approved':False,'execution_permitted':False}


def infer(artifact,history,**kwargs):
    if artifact is None:return {'status':'ABSENT_PRICE_ONLY','used':False,'model_version':None}
    try:
        model=artifact if isinstance(artifact,JSONModel) else JSONModel(artifact)
        return model.predict(history,**kwargs)
    except (ValueError,KeyError,TypeError,IndexError,OverflowError,OSError) as exc:
        return {'status':'FAILED_PRICE_ONLY','used':False,'model_version':None,'error_type':type(exc).__name__}
