"""Bounded CPU models, fitted transforms and genuinely trained temporal conv."""
from pathlib import Path
import time,json
import numpy as np
from scipy.special import expit
from scipy import sparse
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression,RidgeClassifier,Ridge
from sklearn.ensemble import HistGradientBoostingClassifier,RandomForestClassifier,ExtraTreesClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
import joblib

FAMILIES=('ridge','logistic','histgb','randomforest','extratrees','lightgbm','xgboost','catboost','tcn')
SEED=1218

class TCN:
    """12 completed 5m observations ×4 channels; trainable causal k3 convolution.

    NumPy CPU implementation:8 learned filters, ReLU, temporal average, sigmoid.
    Adam trains BOTH convolution and output weights. No GPU/pretrained claims.
    """
    def __init__(self,seed=SEED,epochs=3):self.seed=seed;self.epochs=epochs
    def fit(self,x,y):
        rng=np.random.default_rng(self.seed);self.w=rng.normal(0,.12,(3,4,8));self.b=np.zeros(8)
        self.v=rng.normal(0,.12,8);self.c=np.zeros(1)
        params=[self.w,self.b,self.v,self.c];m=[np.zeros_like(p)for p in params];v=[np.zeros_like(p)for p in params];step=0
        seq=x.reshape(-1,12,4)[:,::-1,:]
        for _ in range(self.epochs):
            for start in range(0,len(x),256):
                ids=rng.permutation(len(x))[start:start+256];s=seq[ids];target=y[ids]
                windows=np.stack([s[:,k:k+10,:]for k in range(3)],axis=2)
                z=np.einsum('ntkc,kcf->ntf',windows,self.w)+self.b;h=np.maximum(z,0).mean(axis=1)
                err=(expit(h@self.v+self.c[0])-target)/len(ids)
                dz=err[:,None,None]*self.v[None,None,:]*(z>0)/10
                grads=[np.einsum('ntkc,ntf->kcf',windows,dz)+.001*self.w,dz.sum(axis=(0,1)),h.T@err+.001*self.v,np.array([err.sum()])]
                step+=1
                for i,(p,g)in enumerate(zip(params,grads)):
                    m[i]=.9*m[i]+.1*g;v[i]=.999*v[i]+.001*g*g
                    p-=.003*(m[i]/(1-.9**step))/(np.sqrt(v[i]/(1-.999**step))+1e-8)
        return self
    def predict_proba(self,x):
        result=[]
        for start in range(0,len(x),4096):
            s=x[start:start+4096].reshape(-1,12,4)[:,::-1,:]
            windows=np.stack([s[:,k:k+10,:]for k in range(3)],axis=2)
            z=np.einsum('ntkc,kcf->ntf',windows,self.w)+self.b
            p=expit(np.maximum(z,0).mean(axis=1)@self.v+self.c[0]);result.extend(p)
        p=np.array(result);return np.c_[1-p,p]

class Model:
    def __init__(self,family,columns,seed=SEED):self.family=family;self.columns=list(columns);self.seed=seed
    def fit(self,x,y):
        t=time.perf_counter();a=x[self.columns].to_numpy(dtype=float);a[~np.isfinite(a)]=np.nan
        self.imputer=SimpleImputer(strategy='median',keep_empty_features=True);a=self.imputer.fit_transform(a)
        self.scaler=StandardScaler();a=self.scaler.fit_transform(a)
        if self.family=='ridge':m=RidgeClassifier(alpha=100)
        elif self.family=='logistic':m=LogisticRegression(C=.1,max_iter=300,random_state=self.seed)
        elif self.family=='histgb':m=HistGradientBoostingClassifier(max_iter=70,max_leaf_nodes=15,l2_regularization=10,random_state=self.seed)
        elif self.family=='randomforest':m=RandomForestClassifier(n_estimators=64,max_depth=6,min_samples_leaf=60,n_jobs=1,random_state=self.seed)
        elif self.family=='extratrees':m=ExtraTreesClassifier(n_estimators=64,max_depth=6,min_samples_leaf=60,n_jobs=1,random_state=self.seed)
        elif self.family=='lightgbm':
            from lightgbm import LGBMClassifier
            m=LGBMClassifier(n_estimators=80,learning_rate=.04,num_leaves=15,max_depth=4,min_child_samples=80,reg_lambda=10,n_jobs=1,verbosity=-1,random_state=self.seed,deterministic=True,force_col_wise=True)
        elif self.family=='xgboost':
            from xgboost import XGBClassifier
            m=XGBClassifier(n_estimators=80,max_depth=3,learning_rate=.04,reg_lambda=10,subsample=.9,colsample_bytree=.9,n_jobs=1,random_state=self.seed,tree_method='hist')
        elif self.family=='catboost':
            from catboost import CatBoostClassifier
            m=CatBoostClassifier(iterations=80,depth=4,learning_rate=.04,l2_leaf_reg=10,thread_count=1,random_seed=self.seed,verbose=False,allow_writing_files=False)
        elif self.family=='tcn':m=TCN(self.seed)
        else:raise ValueError('UNKNOWN_FAMILY')
        y=np.asarray(y,dtype=int)
        self.constant=float(y[0])if len(np.unique(y))<2 else None
        if self.constant is None:m.fit(a,y)
        self.model=m;self.fit_seconds=time.perf_counter()-t;self.rows=len(y)
        self.train_min=np.nanmin(a,axis=0);self.train_max=np.nanmax(a,axis=0)
        return self
    def predict(self,x):
        a=x[self.columns].to_numpy(dtype=float);a[~np.isfinite(a)]=np.nan
        a=self.scaler.transform(self.imputer.transform(a))
        if self.constant is not None:return np.repeat(np.clip(self.constant,.01,.99),len(a))
        if self.family=='ridge':return np.clip(.5+.5*self.model.decision_function(a),.001,.999)
        return np.clip(self.model.predict_proba(a)[:,1],.001,.999)
    def ood(self,x):
        a=x[self.columns].to_numpy(dtype=float);a[~np.isfinite(a)]=np.nan
        a=self.scaler.transform(self.imputer.transform(a))
        return ((a<self.train_min)|(a>self.train_max)).mean(axis=1)

class NewsModel:
    def fit(self,numeric,documents,y):
        self.vectorizer=TfidfVectorizer(max_features=128,min_df=2,ngram_range=(1,2),sublinear_tf=True,stop_words='english')
        docs=np.asarray(documents,dtype=str)
        if not any(t.strip()for t in docs):docs=np.repeat('unavailabletoken',len(docs))
        text=self.vectorizer.fit_transform(docs)
        self.scaler=StandardScaler();a=self.scaler.fit_transform(np.nan_to_num(numeric))
        self.model=LogisticRegression(C=.08,max_iter=300,random_state=SEED)
        self.model.fit(sparse.hstack([text,sparse.csr_matrix(a)],format='csr'),y)
        self.rows=len(y);return self
    def predict(self,numeric,documents):
        x=sparse.hstack([self.vectorizer.transform(np.asarray(documents,dtype=str)),sparse.csr_matrix(self.scaler.transform(np.nan_to_num(numeric)))],format='csr')
        return self.model.predict_proba(x)[:,1]

class Gate:
    def fit(self,x,y):
        self.scaler=StandardScaler();a=self.scaler.fit_transform(np.nan_to_num(x))
        self.constant=float(np.mean(y))if len(np.unique(y))<2 else None
        self.model=LogisticRegression(C=.05,max_iter=300,random_state=SEED)
        if self.constant is None:self.model.fit(a,y)
        self.rows=len(y);return self
    def predict(self,x):
        a=self.scaler.transform(np.nan_to_num(x))
        return np.repeat(self.constant,len(a))if self.constant is not None else self.model.predict_proba(a)[:,1]

def save(model,path,provenance):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);joblib.dump(model,path,compress=3)
    path.with_suffix('.json').write_text(json.dumps(provenance,indent=2,default=str)+'\n')

def bounded_rows(frame,limit=20000):
    return frame.iloc[np.linspace(0,len(frame)-1,min(limit,len(frame)),dtype=int)]
