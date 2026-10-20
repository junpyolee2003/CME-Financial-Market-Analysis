"""Immutable-feature cache for the isolated NQ price research candidate."""
from pathlib import Path
import hashlib,json,os
import pandas as pd
from scripts.work15_price_only_candidate import ROOT,FEATURES,make_dataset
from scripts.work15_work12_source_preflight import audit
from services.trading.bplus.work12.data import load_minute

def dataset(cache_dir):
    pre=audit(ROOT)
    if pre['status']!='SOURCE_READY':raise ValueError('HASH_VERIFIED_WORK12_DATA_REQUIRED')
    source=next(x for x in pre['files'] if x['file']=='market/nq_1min_2022_2025.csv')
    expected=next(x for x in json.loads((ROOT/'docs/competition2026/work12/data_manifest.json').read_text())['files'] if x['path']==source['file'])
    code_hash=hashlib.sha256(make_dataset.__code__.co_code+str(make_dataset.__code__.co_consts).encode()).hexdigest()
    key=hashlib.sha256((expected['sha256']+code_hash+str(FEATURES)).encode()).hexdigest()[:24]
    cache=Path(cache_dir).expanduser().resolve()
    if cache==ROOT or ROOT in cache.parents:raise ValueError('CACHE_MUST_BE_OUTSIDE_REPO')
    cache.mkdir(parents=True,exist_ok=True)
    name=cache/('price_features_'+key+'.pkl')
    if name.exists():
        data=pd.read_pickle(name)
        if not isinstance(data,pd.DataFrame) or not set(FEATURES+['next_open','next_close','label']).issubset(data.columns):
            raise ValueError('FEATURE_CACHE_INVALID')
        print('FEATURE_CACHE_HIT',len(data),flush=True)
        return data
    print('FEATURE_CACHE_MISS_READING_1M_SOURCE',flush=True)
    m,_=load_minute(source['path'])
    print('FEATURE_CACHE_BUILDING_15M',flush=True)
    d=make_dataset(m)
    temp=name.with_suffix('.tmp')
    try:
        d.to_pickle(temp)
        os.replace(temp,name)
    finally:
        if temp.exists():temp.unlink()
    print('FEATURE_CACHE_SAVED',len(d),str(name),flush=True)
    return d
