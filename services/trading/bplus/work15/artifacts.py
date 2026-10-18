"""Verified archive extraction and portable golden inputs. No fitting."""
from pathlib import Path
import argparse,hashlib,json,zipfile
import numpy as np,pandas as pd,joblib
from ..work13.data import dump

ARCHIVES={'work13':'8ba2471a6e8ce4118ee24f5f0db36dada8a5416db7c4a32e44dcd84ea8efa1eb','work14':'743f9b7f059d825673334a35dd34463e3a29447651155777cbd67c24c284f61d'}
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def safe_json(obj):
    if isinstance(obj,dict):return {str(k):safe_json(v) for k,v in obj.items()}
    if isinstance(obj,(list,tuple,np.ndarray)):return [safe_json(v) for v in obj]
    if isinstance(obj,(np.bool_,bool)):return bool(obj)
    if isinstance(obj,(np.integer,int)):return int(obj)
    if isinstance(obj,(np.floating,float)):return float(obj) if np.isfinite(obj) else None
    if obj is None or pd.isna(obj):return None
    if isinstance(obj,pd.Timestamp):return obj.isoformat()
    return obj

def extract(archive,root,work):
    archive=Path(archive);root=Path(root)/work
    if sha(archive)!=ARCHIVES[work]:raise ValueError('UNRECOGNIZED_ARCHIVE_HASH')
    records=[]
    with zipfile.ZipFile(archive) as z:
        # These are user-supplied, previously validated frozen study archives.
        manifest=json.loads(z.read('MANIFEST.json'));entries=manifest.get('files',manifest) if isinstance(manifest,dict) else manifest
        lookup={r.get('path',r.get('file')):r.get('sha256') for r in entries} if isinstance(entries,list) else entries
        for info in z.infolist():
            name=info.filename
            wanted=name.endswith('.joblib') or (name.endswith('_repro.npz') and name.startswith('folds/')) or name in ['selection.json','MODEL_ARTIFACTS.json','SOURCE_COMMIT.json']
            if not wanted:continue
            rel=Path(name)
            if rel.is_absolute() or '..' in rel.parts:raise ValueError('UNSAFE_ARCHIVE_PATH')
            content=z.read(name);digest=hashlib.sha256(content).hexdigest()
            expected=lookup.get(name)
            if expected and isinstance(expected,dict):expected=expected.get('sha256')
            if expected and digest!=expected:raise ValueError('ARCHIVE_MANIFEST_MISMATCH:'+name)
            dest=root/rel;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(content)
            records.append(dict(path=str(dest),relative_path=work+'/'+name,sha256=digest,bytes=len(content),kind='model' if name.endswith('.joblib') else 'reference'))
    return records

def prepare(w13,w14,root,frame,daily):
    root=Path(root).resolve();root.mkdir(parents=True,exist_ok=True)
    records=extract(w13,root,'work13')+extract(w14,root,'work14')
    # Golden features are generated from the restored Work13/14 data pipeline,
    # never reverse-engineered from predictions and never used as live data.
    f=pd.read_pickle(frame);d=pd.read_pickle(daily);cases=[];indices=[]
    selections=json.loads((root/'work14/selection.json').read_text())
    oldsel=json.loads((root/'work13/selection.json').read_text())
    for p in sorted((root/'work13/folds').glob('*/*_repro.npz')):
        z=np.load(p);idx=pd.to_datetime(z['times'],unit='s',utc=True);base=p.name.replace('_repro.npz','');tag=p.parent.name
        algo,rest=base.split('_',1);group,hh=rest.rsplit('_',1);h=int(hh[1:])
        if group=='PMN':pass
        row=next(r for r in oldsel if r['fold']==tag and r['candidate_id']==base+'_meta')
        cases.append(dict(id='w13_'+tag+'_'+base,work='work13',fold=tag,base=base,algorithm=algo,group=group,horizon=h,task='meta',gate=row['gate'],times=[t.isoformat() for t in idx],expected=safe_json(z['pred']),source='ARCHIVED_STORED_PREDICTION'))
        indices.extend(idx)
    # PMN_core base identifiers have an extra underscore: handled below by parser.
    # Work14 arrays cover validation + test. Preserve first64 exactly as W13.
    with zipfile.ZipFile(w14) as z:
        for row in selections:
            if row['variant']=='selected':continue
            cid=row['candidate_id'];v=row['variant'];tag=row['fold'];name=f'predictions/{tag}/{cid}_{v}.npz'
            import io
            a=np.load(io.BytesIO(z.read(name)));idx=pd.to_datetime(a['times'][:64],unit='s',utc=True)
            parts=cid.split('_');group=parts[1];h=int(parts[2][1:]);task=parts[3]
            cases.append(dict(id='w14_'+tag+'_'+cid+'_'+v,work='work14',fold=tag,base=cid,algorithm='linear',group=group,horizon=h,task=task,variant=v,effective_variant=v,gate=row['gate'],vol_cut=row['vol_cut'],base_model_key=row['base_model_key'],times=[t.isoformat() for t in idx],expected=safe_json(a['pred'][:64]),source='ARCHIVED_STORED_PREDICTION'))
            indices.extend(idx)
    for row in selections:
        if row['variant']!='selected':continue
        src=next(c for c in cases if c['id']=='w14_'+row['fold']+'_'+row['candidate_id']+'_'+row['selected_variant'])
        cases.append({**src,'id':'w14_'+row['fold']+'_'+row['candidate_id']+'_selected','variant':'selected','effective_variant':row['selected_variant'],'source':'VALIDATION_SELECTED_ALIAS_NO_NEW_FIT'})
    ix=pd.DatetimeIndex(sorted(set(indices)))
    keep=set(f.attrs['price_columns']+f.attrs['macro_columns']+f.attrs['news_columns'])|{c for c in f if c.startswith('safe_')}|{'document','archive_any','archive_both','regime_id','daily_available_at','warm'}
    gold=f.reindex(ix)[[c for c in f if c in keep]];d=d[[c for c in d if c.startswith('d_')]]
    if gold.atr.isna().all():raise ValueError('GOLDEN_FEATURE_INPUT_MISSING')
    def rows(z):return [dict(at=t.isoformat(),values=safe_json(r.to_dict())) for t,r in z.iterrows()]
    dump(root/'golden_frame.json',rows(gold));dump(root/'golden_daily.json',rows(d));dump(root/'cases.json',cases)
    pd.DataFrame([{'at':r['at'],**r['values']} for r in rows(gold)]).to_csv(root/'Golden_Feature_Examples.csv',index=False,float_format='%.17g')
    files=[]
    for p in sorted(root.rglob('*')):
        if p.is_file() and p.name!='manifest.json':files.append(dict(path=str(p.relative_to(root)),sha256=sha(p),bytes=p.stat().st_size))
    dump(root/'manifest.json',dict(version='work15.artifacts.v1',archives=ARCHIVES,files=files,golden_input_source=dict(frame_sha256=sha(frame),daily_sha256=sha(daily),note='Work13/14 restored pipeline inputs, not included in original model ZIP; portable golden vectors derived without refitting'),cases=len(cases),golden_rows=len(gold),execution_permitted=False))
    print('ARTIFACTS_READY',len(records),'cases',len(cases),'features',len(gold),flush=True)

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--work13',required=True);a.add_argument('--work14',required=True);a.add_argument('--out',default='work15/assets');a.add_argument('--frame',default='work14/cache/focused.pkl');a.add_argument('--daily',default='work14/cache/daily.pkl');v=a.parse_args();prepare(v.work13,v.work14,v.out,v.frame,v.daily)
