"""Reconstruct actual fit-row usage; never equate holdings with used training rows."""
from pathlib import Path
import json,re
import numpy as np,pandas as pd,joblib
from .data import dump
from .models import Bundle

def run(out):
    out=Path(out);x=pd.read_pickle(out/'cache/frame.pkl');f=x[(x.index.minute%15==0)&(x.warm==True)&(x.index>=pd.Timestamp('2023-01-01',tz='UTC'))];rows=[];feature=[]
    labels={h:pd.read_pickle(out/'cache'/f'labels_{h}.pkl') for h in [30,60,240]}
    for path in sorted((out/'models').rglob('*.joblib')):
        meta=json.loads(path.with_suffix('.json').read_text())
        if 'features' not in meta:continue
        m=joblib.load(path);h=meta['horizon'];l=labels[h]
        use=(f.index>=pd.Timestamp(meta['fit_start']))&(f.index<=pd.Timestamp(meta['fit_feature_end']))&l.long_R.notna()&l.short_R.notna()&(l.end_sec<=meta['fit_label_end_sec'])
        rg=re.search(r'_R([0-3])_',path.name)
        if rg:use&=(f.regime_id==int(rg[1]))
        tr=f[use];assert len(tr)==m.rows,(str(path),len(tr),m.rows)
        rows.append({'model':str(path.relative_to(out)),'role':meta['role'],'algorithm':meta['algorithm'],'group':meta['group'],'horizon':h,'fit_rows':len(tr),'archive_any_rows':int(tr.archive_any.sum()),'archive_both_rows':int(tr.archive_both.sum()),'nonempty_latest_document_rows':int(tr.document.ne('').sum()) if m.text else 0,'unique_latest_document_texts':int(tr.loc[tr.document.ne(''),'document'].nunique()) if m.text else 0,'TFIDF_active':bool(getattr(m,'text_active',False)),'TFIDF_terms':len(m.tfidf.vocabulary_) if getattr(m,'text_active',False) else 0,'features':len(m.columns)})
        for c in m.columns:
            if c.startswith('macro_') and not c.endswith('_missing'):feature.append({'model':str(path.relative_to(out)),'feature':c,'nonmissing_train_rows':int(tr[c].notna().sum()),'total_train_rows':len(tr)})
    pd.DataFrame(rows).to_csv(out/'training_data_usage.csv',index=False);pd.DataFrame(feature).to_csv(out/'macro_training_usage.csv.gz',index=False)
    dump(out/'audit/training_usage_summary.json',{'base_bundle_files':len(rows),'fit_rows_reconstruction_all_match':True,'largest_fit_rows':max(r['fit_rows'] for r in rows),'raw_news_messages':74702,'supervised_all_raw_messages_claim':False,'note':'Numeric windows include all prior stories in archive, text is only the most recent <=60m 1600-char document. Unique text is not unique original source ID. Counts across overlapping fits must not be added as unique examples.'})
if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser();a.add_argument('--out',required=True);v=a.parse_args();run(v.out)
