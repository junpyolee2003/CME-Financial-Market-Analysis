"""Independent verification of serialized Stage 1 release artifacts."""
import argparse,json
from pathlib import Path
import numpy as np
import pandas as pd
from .market_qa import sha,aggregate


def verify(directory):
    root=Path(directory);manifest=json.loads((root/'release_manifest.json').read_text())
    for name,expected in manifest['output_sha256'].items():
        if sha(root/name)!=expected:raise ValueError('OUTPUT_HASH_MISMATCH: '+name)
    registry=json.loads((root/'feature_registry.json').read_text())
    if not registry:raise ValueError('NO_REAL_AXIS1_FEATURES')
    counts={};checked=0
    frames={n:pd.read_csv(root/f'mnq_axis1_{n}m.csv.gz') for n in (1,5,15)}
    for n,p in frames.items():
        t=pd.to_datetime(p.decision_time_utc,utc=True)
        if t.duplicated().any() or not t.is_monotonic_increasing:raise ValueError('PRICE_ORDER')
        if p.execution_permitted.any() or p.research_approved.any():raise ValueError('UNAUTHORIZED_APPROVAL')
        for f in registry:
            stem='axis1__'+f;mask=p[stem+'__missing']
            a=pd.to_datetime(p[stem+'__available_at_utc'],utc=True)
            published=pd.to_datetime(p[stem+'__published_at_utc'],utc=True)
            if ((a>t)|(published>a)).any():raise ValueError('FEATURE_AVAILABILITY_LEAK')
            if not p[stem].isna().equals(mask):raise ValueError('MISSING_MASK_MISMATCH')
            checked+=int((~mask).sum())
        for split,nextpart in (('train','validation'),('validation','test')):
            cut=t[p.partition.eq(nextpart)].iloc[0]
            for h in (5,15):
                end=pd.to_datetime(p.loc[p.split.eq(split),f'target_end_{h}m_utc'],utc=True)
                if (end>=cut).any():raise ValueError('TARGET_SPLIT_LEAK')
        lookup={(r.segment_id,r.decision_time_utc):r.close for r in p.itertuples()}
        for h in (5,15):
            end=t+pd.Timedelta(minutes=h)
            future=np.array([lookup.get((seg,s.isoformat()),np.nan) for seg,s in zip(p.segment_id,end)])
            expected=future/p.close.to_numpy()-1
            if not np.allclose(expected,p[f'target_return_{h}m'],equal_nan=True,atol=1e-10):raise ValueError('TARGET_SEGMENT_LEAK_OR_VALUE_MISMATCH')
        counts[str(n)]=len(p)
    for n in (5,15):
        expected=aggregate(frames[1],n);actual=frames[n]
        if expected.decision_time_utc.tolist()!=actual.decision_time_utc.tolist():raise ValueError('AGGREGATION_TIME_MISMATCH')
        for c in ('open','high','low','close','volume'):
            if not np.allclose(expected[c],actual[c],atol=1e-9):raise ValueError('AGGREGATION_VALUE_MISMATCH')
        available=pd.to_datetime(frames[1][f'm{n}__feature_available_at_utc'],utc=True)
        decisions=pd.to_datetime(frames[1].decision_time_utc,utc=True)
        if (available>decisions).any():raise ValueError('COMPLETED_BAR_FUTURE_LEAK')
        valid={(r.segment_id,r.decision_time_utc) for r in actual.itertuples()}
        for seg,stamp in zip(frames[1].segment_id,frames[1][f'm{n}__feature_available_at_utc']):
            if pd.notna(stamp) and (seg,stamp) not in valid:raise ValueError('CONTEXT_CROSSES_SEGMENT')
    return {'status':'PASS','actual_rows_by_minutes':counts,'verified_nonmissing_pit_cells_all_resolutions':checked,
            'output_hashes_verified':len(manifest['output_sha256']),'feature_availability_violations':0,
            'target_split_violations':0,'aggregation_mismatches':0,'context_segment_violations':0,'execution_permitted':False}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('directory');args=parser.parse_args()
    print(json.dumps(verify(args.directory),indent=2))

if __name__=='__main__':main()
