from pathlib import Path
import time
import numpy as np,pandas as pd
from scipy import sparse
from scipy.special import expit
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import Ridge,LogisticRegression
from lightgbm import LGBMRegressor,LGBMClassifier
from .data import dump
import joblib
SEED=131018

class Bundle:
    def __init__(self,algorithm,columns,text=False):self.algorithm=algorithm;self.columns=list(columns);self.text=text
    def transform(self,x,fit=False):
        a=x[self.columns].to_numpy(float);a[~np.isfinite(a)]=np.nan
        if fit:
            self.imp=SimpleImputer(keep_empty_features=True,add_indicator=True);self.scaler=StandardScaler()
            a=self.scaler.fit_transform(self.imp.fit_transform(a))
        else:a=self.scaler.transform(self.imp.transform(a))
        if self.text:
            docs=x.document.fillna('').astype(str).to_numpy()
            if fit:
                self.text_active=sum(bool(d.strip())for d in docs)>=3
                if self.text_active:
                    self.tfidf=TfidfVectorizer(max_features=192,min_df=3,ngram_range=(1,2),sublinear_tf=True,stop_words='english')
                    try:b=self.tfidf.fit_transform(docs)
                    except ValueError:self.text_active=False
            elif self.text_active:b=self.tfidf.transform(docs)
            if self.text_active:a=np.c_[a,b.toarray()]
        return a
    def fit(self,x,l):
        a=self.transform(x,True);self.heads={};t=time.perf_counter()
        targets={'net':l[['long_R','short_R']].to_numpy().clip(-10,10),'direction':l.direction.fillna((l.long_R>l.short_R).astype(float)).to_numpy().astype(int),'triple':np.where(l[['long_R','short_R']].max(axis=1)<=0,0,np.where(l.long_R>=l.short_R,1,2))}
        for task,y in targets.items():
            if task=='net':
                if self.algorithm=='linear':m=Ridge(alpha=500)
                else:m=None
                if m is None:
                    ms=[]
                    for i in range(2):
                        model=LGBMRegressor(n_estimators=55,num_leaves=9,max_depth=4,learning_rate=.04,min_child_samples=150,reg_lambda=100,n_jobs=1,verbosity=-1,random_state=SEED,deterministic=True,force_col_wise=True)
                        model.fit(a,y[:,i]);ms.append(model)
                    m=ms
                else:m.fit(a,y)
            else:
                if len(np.unique(y))<2:m=float(y[0])
                elif self.algorithm=='linear':m=LogisticRegression(C=.02,max_iter=180,random_state=SEED).fit(a,y)
                else:m=LGBMClassifier(n_estimators=55,num_leaves=9,max_depth=4,learning_rate=.04,min_child_samples=150,reg_lambda=100,n_jobs=1,verbosity=-1,random_state=SEED,deterministic=True,force_col_wise=True).fit(a,y)
            self.heads[task]=m
        self.rows=len(x);self.seconds=time.perf_counter()-t;return self
    def predict(self,x):
        a=self.transform(x);m=self.heads['net'];net=np.column_stack([z.predict(a) for z in m]) if isinstance(m,list) else m.predict(a)
        vals=[net[:,0],net[:,1]]
        for task in ['direction','triple']:
            m=self.heads[task];nc=2 if task=='direction' else 3
            p=np.zeros((len(a),nc))
            if isinstance(m,float):p[:,int(m)]=1
            else:
                pr=m.predict_proba(a)
                for j,c in enumerate(m.classes_):p[:,int(c)]=pr[:,j]
            if task=='direction':vals.append(p[:,1])
            else:vals.extend([p[:,0],p[:,1],p[:,2]])
        return np.column_stack(vals) # longR,shortR,pup,phold,plong,pshort

class Meta:
    def fit(self,features,target,regression=False):
        self.imp=SimpleImputer(keep_empty_features=True);self.sc=StandardScaler();a=self.sc.fit_transform(self.imp.fit_transform(features));self.regression=regression
        if regression:self.model=Ridge(alpha=500).fit(a,np.clip(target,-10,10));self.constant=None
        elif len(np.unique(target))<2:self.constant=float(np.mean(target));self.model=None
        else:self.constant=None;self.model=LogisticRegression(C=.03,max_iter=250,random_state=SEED).fit(a,target)
        return self
    def predict(self,features):
        a=self.sc.transform(self.imp.transform(features))
        if self.constant is not None:return np.repeat(self.constant,len(a))
        return self.model.predict(a) if self.regression else self.model.predict_proba(a)[:,1]

def meta_features(p,x):
    return np.c_[p,x[['atr','ret3','vol12','ma_distance','own_trend20','own_vol20','rth','archive_any']].to_numpy(float)]

def save(model,path,meta):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);joblib.dump(model,path,compress=3);dump(path.with_suffix('.json'),meta)
