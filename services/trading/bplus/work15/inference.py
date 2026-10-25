"""Hash-pinned Work13/14 models and inference; no fitting or order methods."""
from pathlib import Path
import json,hashlib,threading
import numpy as np,pandas as pd,joblib
from scipy.special import logit
from ..work13.models import meta_features
from ..work13.pipeline import score_signals
from ..work14.research import make_signal

class FrozenModels:
    def __init__(self,root):
        self.root=Path(root).resolve();self.manifest=json.loads((self.root/'manifest.json').read_text());self.files={r['path']:r for r in self.manifest['files']};self.models={};self.lock=threading.RLock()
        for p in ['cases.json','golden_frame.json','golden_daily.json']:self.verify(p)
        self.cases={r['id']:r for r in json.loads((self.root/'cases.json').read_text())}
        def load_frame(name):
            rows=json.loads((self.root/name).read_text());z=pd.DataFrame([r['values'] for r in rows],index=pd.to_datetime([r['at'] for r in rows],utc=True))
            if 'daily_available_at' in z:z['daily_available_at']=pd.to_datetime(z.daily_available_at,utc=True)
            return z
        self.golden=load_frame('golden_frame.json');self.daily=load_frame('golden_daily.json')
    def verify(self,rel):
        if rel not in self.files:raise ValueError('MODEL_OR_FIXTURE_NOT_PINNED')
        p=self.root/rel
        if self.root not in p.resolve().parents:raise ValueError('UNSAFE_MODEL_PATH')
        if hashlib.sha256(p.read_bytes()).hexdigest()!=self.files[rel]['sha256']:raise ValueError('ARTIFACT_HASH_MISMATCH:'+rel)
        return p
    def load(self,rel):
        with self.lock:
            if rel not in self.models:self.models[rel]=joblib.load(self.verify(rel))
            return self.models[rel]
    def load_all(self):
        result=[]
        for rel in sorted(self.files):
            if not rel.endswith('.joblib'):continue
            m=self.load(rel);result.append(dict(path=rel,type=type(m).__name__,sha256=self.files[rel]['sha256'],loaded=True))
        return result
    def w13(self,case,x):
        tag=case['fold'];a=case['algorithm'];g=case['group'];h=case['horizon'];base={}
        def pred(group):
            if group not in base:
                bundle=self.load(f'work13/models/{tag}/{a}_{group}_{h}_outer.joblib')
                # The frozen Work13 bundle owns its trained input schema.
                # Unobserved historic supplier/daily features are missing,
                # never synthesized from short intraday observations.
                frame=x.reindex(columns=x.columns.union(bundle.columns))
                base[group]=bundle.predict(frame)
            return base[group]
        if g in ['R','H']:
            rr=pred('PMN').copy()
            for reg in range(4):
                rel=f'work13/models/{tag}/{a}_R{reg}_{h}_outer.joblib'
                if rel in self.files:
                    p=self.load(rel).predict(x);mask=x.regime_id.to_numpy()==reg;rr[mask]=p[mask]
            base['R']=rr
        if g=='H':
            hm=self.load(f'work13/models/{tag}/{a}_H_{h}.joblib');dm=hm['daily'];d=self.daily.reindex(pd.DatetimeIndex(x.daily_available_at))[dm['cols']]
            dp=np.clip(dm['model'].predict(dm['sc'].transform(dm['imp'].transform(d))),0,1)
            ho=np.c_[pred('P'),pred('PMN'),base['R'],dp,x[['own_trend20','own_vol20','rth']].to_numpy()]
            hp=sum(hm['weights'][i]*base[k] for i,k in enumerate(['P','PMN','R']));hp[:,:2]=hm['hybrid'].predict(ho);base['H']=hp
        p=base[g] if g in base else pred(g)
        meta=self.load(f'work13/models/{tag}/{a}_{g}_{h}_meta.joblib')
        return np.c_[p,meta.predict(meta_features(p,x))]
    def predict(self,case_id,x):
        case=self.cases[case_id]
        if case['work']=='work13':return self.w13(case,x)
        v=case['effective_variant'];tag=case['fold'];cid=case['base']
        if v=='original':return self.w13(case,x)
        pt=self.load(f'work14/models/{tag}/{case["base_model_key"]}_outer.joblib').predict(x)
        if not v.startswith('ev_'):
            meta=self.load(f'work14/models/{tag}/{cid}_{v}_meta.joblib');return np.c_[pt,meta.predict(meta_features(pt,x))]
        ev=self.load(f'work14/models/{tag}/{cid}_{v}_ev.joblib');z=meta_features(pt,x);raw=ev['prob'].predict(z)
        pp=ev['platt'].predict_proba(logit(np.clip(raw,.001,.999)).reshape(-1,1))[:,1] if ev['platt'] is not None else np.repeat(ev['constant'],len(x))
        return np.c_[pt,pp,ev['ev'].predict(z),pp*ev['win']+(1-pp)*ev['loss']]
    def signal(self,case_id,x,p):
        c=self.cases[case_id];x=x.copy();x.attrs['vol_cut']=c.get('vol_cut',0.)
        # Model *direction* is independent of research order admission.
        # With short actual history the fitted model can impute missing
        # indicators, but ATR-based stop/target estimates are unavailable.
        # Never pass NaN protective levels into the hash-chained journal.
        if ('atr' not in x or not np.isfinite(float(x['atr'].iloc[-1]))
            or float(x['atr'].iloc[-1])<=0):
            return dict(side='HOLD',stop_points=None,target_points=None,
                        horizon_minutes=int(c['horizon']),gate=float(c['gate']),
                        execution_permitted=False,reason='ATR_NOT_OBSERVED')
        s=score_signals(p,c['task'],c['gate'],x,c['horizon']) if c['work']=='work13' else make_signal(p,x,c['horizon'],c['task'],c['effective_variant'],c['gate'])
        r=s.iloc[-1]
        stop,target=float(r.stop),float(r.target)
        if (not np.isfinite([stop,target]).all() or stop<=0 or target<=0):
            return dict(side='HOLD',stop_points=None,target_points=None,
                        horizon_minutes=int(c['horizon']),gate=float(c['gate']),
                        execution_permitted=False,reason='PROTECTIVE_LEVEL_NOT_OBSERVED')
        return dict(side={-1:'SHORT',0:'HOLD',1:'LONG'}[int(r.side)],stop_points=stop,target_points=target,horizon_minutes=int(r.minutes),gate=float(c['gate']),execution_permitted=False)
    def frame_for(self,case_id,count=64):
        ix=pd.to_datetime(self.cases[case_id]['times'][:count],utc=True);return self.golden.reindex(ix)
