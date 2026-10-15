"""Pinned original evidence. Raw team source models are never imported/executed."""
import csv
from hashlib import sha1
import json
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]


def catalog(asset=None):
    rows=json.loads((ROOT/'research_sources/manifest.json').read_text())['records']
    rows=[r for r in rows if asset is None or r['asset']==asset.upper()]
    return {'status':'VERSIONED_ORIGINAL_RESEARCH','files':[{**r,'evidence_id':r['blob_sha'],
        'source_url':'https://github.com/junpyolee2003/CME-Financial-Market-Analysis/blob/'+r['source_commit']+'/'+quote(r['original_path'])} for r in rows],
        'current_inference':False,'execution_permitted':False}


def detail(evidence_id, offset=0, limit=25):
    record=next((r for r in catalog()['files'] if r['evidence_id']==evidence_id),None)
    if record is None:raise KeyError(evidence_id)
    p=ROOT/record['path']
    if not p.is_file():return {**record,'status':'NOT_MATERIALIZED','content':None}
    data=p.read_bytes()
    digest=sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
    if digest!=record['blob_sha']:return {**record,'status':'INTEGRITY_FAILURE','content':None}
    suffix=p.suffix.lower()
    limit=max(1,min(limit,100));offset=max(0,offset)
    if suffix=='.csv':
        with p.open(encoding='utf-8-sig',newline='') as f:
            reader=csv.DictReader(f);columns=reader.fieldnames;rows=[]
            total=0
            for i,row in enumerate(reader):
                if offset<=i<offset+limit:rows.append(row)
                total+=1
        content={'columns':columns,'rows':rows,'total_rows':total,'offset':offset,'limit':limit}
    elif suffix in ('.json','.md','.yaml','.yml','.py'):
        # bounded plain text, never execute/import stored source or render HTML.
        content={'text':data.decode('utf-8-sig')[:40000],'truncated':len(data)>40000}
    else:content={'source_url':record['source_url'],'rendered_inline':False}
    return {**record,'status':'VERIFIED_PINNED_BLOB','content':content}
