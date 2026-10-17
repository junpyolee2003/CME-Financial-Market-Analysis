"""Build actual SDK workflow and a self-contained source/model transfer ZIP."""
import hashlib
import inspect
import json
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from .server import output_contract

ROOT=Path(__file__).resolve().parents[4]


def workflow(data,*,url='http://127.0.0.1:8767/strategy/v1/step',capability='REPLACE_WITH_LOCAL_CAPABILITY_32_CHARS_MINIMUM'):
    return {'id':'mnq-work10-integrated-research','version':'1.0.0','name':'MNQ integrated research strategy (LOCAL FAKE ONLY)',
        'nodes':[{'id':'start','type':'StartNode'},
            {'id':'rpc','type':'HTTPRequestNode','method':'POST','url':url,'body':data,
             'headers':{'X-MNQ-Local-Capability':capability},'auth_required':False,'timeout_seconds':15},
            {'id':'native','type':'CodeNode','data':'{{ nodes.rpc.response }}',
             'code':inspect.getsource(output_contract)+'\ndef execute(data,params,context):\n    return output_contract(data)\n'}],
        'edges':[{'from':'start','to':'rpc'},{'from':'rpc','to':'native'}],'credentials':[]}


def build(out,*,sample,models,readme,plan):
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    # No runtime DB/session/environment/large training data is copied.
    source_paths=list((ROOT/'services/trading').rglob('*.py'))
    source_paths += [ROOT/'services/__init__.py'] if (ROOT/'services/__init__.py').exists() else []
    source_paths += [ROOT/'scripts/work10_strategy.py',ROOT/'scripts/validate_work10_strategy.py',ROOT/'requirements-api.txt']
    for src in source_paths:
        if '__pycache__' in src.parts:continue
        dst=out/src.relative_to(ROOT);dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(src.read_bytes())
    (out/'workflow.json').write_text(json.dumps(workflow(sample),indent=2)+'\n')
    (out/'input.example.json').write_text(json.dumps(sample,indent=2)+'\n')
    (out/'scenario.json').write_text(json.dumps(plan,indent=2)+'\n')
    (out/'context.example.json').write_text(json.dumps(plan['context'],indent=2)+'\n')
    (out/'model-manifest.json').write_text(json.dumps({'default_operating_model':None,'models':[
        {'path':'models/'+name+'.json','model_hash':b['model_hash'],'purpose':'EXISTING_SYNTHETIC_SDK_COMPATIBILITY_FIXTURE_NOT_BEST_MODEL',
         'scope':b['scope'],'feature_version':b['feature_version'],'feature_order':b['transform']['names'],
         'missing_policy':'FIXED_TRAIN_MEDIANS_AND_MASK','performance_approved':False} for name,b in models.items()],
        'replacement':'new explicit strategy ledger and artifact hash; no frozen Forward edits','execution_permitted':False},indent=2)+'\n')
    (out/'models').mkdir()
    for name,b in models.items():(out/'models'/(name+'.json')).write_text(json.dumps(b,indent=2)+'\n')
    (out/'README.md').write_text(readme)
    (out/'requirements.txt').write_text('programgarden==2.6.5\nprogramgarden-core==2.6.2\nprogramgarden-finance==2.0.2\nhttpx==0.28.1\nwebsockets>=15,<16\njsonschema==4.26.0\npandas==2.2.3\nnumpy==2.3.5\n')
    (out/'.env.example').write_text('MNQ_STRATEGY_HOST=127.0.0.1\nMNQ_STRATEGY_PORT=8767\nMNQ_STRATEGY_LEDGER=./runtime/strategy.sqlite3\nMNQ_LOCAL_CAPABILITY_FILE=./runtime/local-capability.txt\n# Optional: explicit local model path / readonly Gold inbox / readonly Forward source\nMNQ_MODEL_ARTIFACT=\nMNQ_GOLD_INBOX=\nMNQ_FORWARD_SOURCE=\n# No LS keys, Telegram login or external broker credentials belong in this package.\n')
    schema={'$schema':'https://json-schema.org/draft/2020-12/schema','type':'object','additionalProperties':False,
        'required':['completed_bar'],'properties':{'completed_bar':{'type':'object','required':['contract','close_time','received_at','complete','open','high','low','close','volume'],
        'properties':{'contract':{'type':'string'},'close_time':{'type':'string'},'received_at':{'type':'string'},'complete':{'const':True},
        **{n:{'type':'number'} for n in ('open','high','low','close','volume')}}},'news_snapshot':{'type':['object','null']},'state':{'type':['object','null']},'external_features':{'type':['object','null']}}}
    (out/'input.schema.json').write_text(json.dumps(schema,indent=2)+'\n')
    (out/'output.schema.json').write_text(json.dumps({'type':'object','required':['decision','contract','bar_time','version','model_version','state_hash','execution_permitted'],
        'properties':{'decision':{'enum':['LONG','SHORT','HOLD']},'execution_permitted':{'const':False}}},indent=2)+'\n')
    files={str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.rglob('*')) if p.is_file()}
    (out/'MANIFEST.json').write_text(json.dumps({'version':'work10.transfer.v1','files':files,'external_orders':0},indent=2)+'\n')
    zip_path=out.with_suffix('.zip')
    with ZipFile(zip_path,'x',ZIP_DEFLATED) as archive:
        for path in sorted(out.rglob('*')):
            if path.is_file():archive.write(path,str(path.relative_to(out)))
    return {'package_files':len(files)+1,'zip_sha256':hashlib.sha256(zip_path.read_bytes()).hexdigest(),'zip_bytes':zip_path.stat().st_size}
