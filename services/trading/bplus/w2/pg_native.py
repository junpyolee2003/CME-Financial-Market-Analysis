"""Measured local ProgramGarden SDK native-model feasibility, not hosted proof.

Original frozen JSON model bundles only; no pickle, fitting, registry promotion,
broker nodes, credentials, network client or user-board mutations.
"""
import asyncio
import csv
import gzip
import hashlib
import importlib.metadata
import json
import platform
try:
    import resource
except ImportError: # Windows CLI: unavailable measurement is never a zero claim.
    resource=None
import tempfile
import time
from pathlib import Path
from ..quant.core_ml.portable import core_predict, core_digest
from ..quant.r1.portable import combine
from ..policy import portable_decide
from ..w1.models import validate_study, _study
from .portable import cfa_completed, native_payload

ROOT=Path(__file__).resolve().parents[3]
TOLERANCES={'version':'w2.native.preregistered.v1','prediction_abs':1e-12,
            'prediction_relative':0.,'cfa_abs':1e-9,'cfa_relative':1e-9,
            'technical_abs':1e-9,'technical_relative':1e-9,
            'discrete_required_fraction':1.,'hashes_required_fraction':1.,
            'reason':'Same Python arithmetic uses original snapshots; independently recomputed rolling moments allow rounding only.'}


def code_text():
    paths=[ROOT/'trading/bplus/quant/core_ml/portable.py', ROOT/'trading/bplus/quant/r1/portable.py',
           ROOT/'trading/bplus/policy.py',ROOT/'trading/bplus/w2/portable.py']
    code='\n'.join('\n'.join(line for line in p.read_text().splitlines() if not line.startswith('from ..')) for p in paths)
    return code+"\ndef execute(data,params,context):\n    if data.get('operation')=='POLICY_QA':return portable_decide(data['policy'])\n    return native_payload(data)\n"


def workflow(data, code=None):
    return {'id':'w2-native-research','version':'1.0.0','name':'W2 offline frozen research inference',
            'nodes':[{'id':'start','type':'StartNode'},
                     {'id':'native','type':'CodeNode','code':code or code_text(),'data':data}],
            'edges':[{'from':'start','to':'native'}],'credentials':[]}


def _native_expected(data):
    # CodeNode receives source, not imports of repository modules.
    return native_payload(data)


def sdk_capabilities():
    """Bounded safe sandbox probes, no actual files/network/credentials read.

    Forbidden operations are screened before execution. Timeout uses a finite
    sleep in an isolated SDK worker and verifies the pool can execute again.
    No default sandbox rule is widened to make the experiment pass.
    """
    from programgarden_core.code_node import compile_code_node
    from programgarden.code_worker import get_code_worker_pool, run_code_node_sandboxed
    imports={}
    for name in ('math','json','statistics','numpy','pandas','lightgbm','xgboost','sqlite3','pathlib','urllib'):
        source='import '+name+'\ndef execute(data,params,context):\n    return 1\n'
        result=compile_code_node(source,'capability',screen=True)
        imports[name]={'accepted':result.ok,'error_code':str(result.error_code) if result.error_code else None}
    file_probe=compile_code_node("def execute(data,params,context):\n    return open('W2_QA_NEVER_OPENED')\n",'file-guard',screen=True)
    if file_probe.ok:raise AssertionError('W2_FILE_IO_UNEXPECTEDLY_ALLOWED')
    pool=get_code_worker_pool()
    if not pool.usable:
        return {'imports':imports,'file_io_compile_blocked':True,'timeout_status':'BLOCKED_NO_ISOLATED_SDK_POOL',
                'isolated_worker_verified':False,'hosted_environment_verified':False}
    common={'node_id':'w2-fault-probe','data':{},'params':{},'ctx_snapshot':{}}
    failure=run_code_node_sandboxed(code="def execute(data,params,context):\n    raise ValueError('W2_SYNTHETIC_FAULT')\n",**common)
    start=time.perf_counter()
    timeout=run_code_node_sandboxed(code='import time\ndef execute(data,params,context):\n    time.sleep(.3)\n    return 1\n',timeout=.05,**common)
    elapsed=time.perf_counter()-start
    restored=run_code_node_sandboxed(code="def execute(data,params,context):\n    return {'status':'RECOVERED','execution_permitted':False}\n",**common)
    if failure.get('ok') or timeout.get('ok') or not restored.get('ok'):
        raise AssertionError('W2_SDK_FAULT_OR_RESTART_PROTECTION')
    return {'imports':imports,'file_io_compile_blocked':True,'isolated_worker_verified':True,
        'exception_error_code':failure.get('error_code'),'timeout_error_code':timeout.get('error_code'),
        'timeout_probe_budget_seconds':.05,'timeout_probe_elapsed_seconds':elapsed,
        'post_timeout_recovery_verified':True,'hosted_environment_verified':False,
        'native_json_tree_arithmetic_required':True,'native_libraries_installed_in_codenode':False,
        'native_stateful_sqlite_in_codenode':False}


def _close(a,b,*,tol=1e-12):
    if type(a) is float or type(b) is float:
        return type(a) in (int,float) and type(b) in (int,float) and abs(a-b)<=tol
    if type(a) is not type(b):return False
    if isinstance(a,dict):return a.keys()==b.keys() and all(_close(a[k],b[k],tol=tol) for k in a)
    if isinstance(a,list):return len(a)==len(b) and all(_close(x,y,tol=tol) for x,y in zip(a,b))
    return a==b


async def execute_one(executor,spec,*,timeout=30):
    start=time.perf_counter(); valid=executor.validate(spec); validated=time.perf_counter()
    if not valid.is_valid:raise ValueError('W2_WORKFLOW_VALIDATION:'+valid.model_dump_json())
    with tempfile.TemporaryDirectory(prefix='w2-native-sdk-') as temp:
        job=await executor.execute(spec,context_params={'dry_run':True,'max_cycles':1},storage_dir=temp)
        loaded=time.perf_counter();await asyncio.wait_for(job._task,timeout)
        node=job.get_state()['nodes']['native'];end=time.perf_counter()
        if node['state']!='completed':raise RuntimeError('W2_NATIVE_NODE_FAILED:'+str(node))
        return node['outputs'].get('result'),{'validate_seconds':validated-start,
            'workflow_load_seconds':loaded-validated,'execute_seconds':end-loaded,'total_seconds':end-start,
            'serialized_workflow_bytes':len(json.dumps(spec).encode())}


def _bars(path,minutes=5):
    with gzip.open(Path(path)/('mnq_'+str(minutes)+'m.csv.gz'),'rt') as f:rows=list(csv.DictReader(f))
    for r in rows:
        for n in ('open','high','low','close','volume'):r[n]=float(r[n])
        r['complete']=r.get('input_bars')==str(minutes)
    return rows


async def run_native(study_path,archive_path,out):
    """Six frozen fold timestamps × 12 actual models; no new evaluation claim."""
    from programgarden import WorkflowExecutor
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    prereg={'tolerances':TOLERANCES,'selection':'FIRST_EXISTING_OUTER_EVAL_TIMESTAMP_PER_FOLD',
            'code_sha256':hashlib.sha256(code_text().encode()).hexdigest(),
            'source_study_validation':validate_study(study_path),'final_bundle_inference_count':0,
            'scope':'PREVIOUSLY_EXPOSED_DEVELOPMENT_WFO_REPLAY_NOT_INDEPENDENT_EVIDENCE'}
    prereg['plan_hash']=core_digest(prereg)
    (out/'native_plan.json').write_text(json.dumps(prereg,indent=2)+'\n') # BEFORE comparisons
    study=_study(str(Path(study_path).resolve()));bars=_bars(archive_path);bars15=_bars(archive_path,15);index={b['decision_time_utc']:i for i,b in enumerate(bars)}
    capabilities=sdk_capabilities()
    executor=WorkflowExecutor(allow_code_node=True);code=code_text();cases=[];feature_cells=0;max_delta=0.;max_cfa_delta=0.;first_spec=None
    for foldno,fold in enumerate(study['plan']['folds']):
        at=fold['eval_times'][0];row=study['index'][at];i=index[at]
        segment=bars[i]['segment_id']
        history=[b for b in bars[:i+1] if b['segment_id']==segment]
        context15=[b for b in bars15 if b['segment_id']==segment and b['decision_time_utc']<=at]
        models={f'{h}:{k}':study['bundles'][(foldno,h,k)] for h in (5,15,60) for k in ('ridge','logistic','lightgbm','xgboost')}
        data={'features':row['features'],'models':models,'plan_hash':study['plan']['plan_hash'],'bars':history,'bars15':context15}
        local_start=time.perf_counter();expected=_native_expected(data);local_compute=time.perf_counter()-local_start
        spec=workflow(data,code)
        if first_spec is None:first_spec=spec
        actual,timing=await execute_one(executor,spec)
        timing['local_reference_inference_and_features_seconds']=local_compute
        timing['native_execution_includes_sandbox_and_scheduling']=True
        if not _close(actual,expected,tol=TOLERANCES['prediction_abs']):raise AssertionError('W2_NATIVE_PARITY_MISMATCH')
        if actual['decision']['quantity']!=0 or actual['decision']['side']!='FLAT' or actual['execution_permitted'] is not False:
            raise AssertionError('W2_RESEARCH_RELEASE_BYPASS')
        # Compare independently recomputed causal CFA moments with the frozen
        # pandas-derived input, not just two copies of the same new function.
        comparisons=[]
        for name,value in {**actual['cfa'],**actual['technical']}.items():
            reference=row['features']['values'][name]
            if value is None or reference is None:
                if value is not reference:raise AssertionError('W2_CFA_MISSING_PARITY')
                delta=None
            else:
                delta=abs(value-reference);max_delta=max(max_delta,delta)
                if name.startswith('cfa.'):max_cfa_delta=max(max_cfa_delta,delta)
                if delta>TOLERANCES['cfa_abs']+TOLERANCES['cfa_relative']*abs(reference):raise AssertionError((name,value,reference))
            feature_cells+=1;comparisons.append({'name':name,'absolute_error':delta})
        cases.append({'fold':foldno,'decision_time_utc':at,'models':12,'forecast_hashes':{k:v['prediction_hash'] for k,v in actual['forecasts'].items()},
            'ensemble_hashes':{k:v['prediction_hash'] for k,v in actual['ensembles'].items()},
            'source_feature_hash':row['features']['feature_vector_hash'],'source_model_hashes':{k:v['model_hash'] for k,v in models.items()},
            'output_hash':core_digest(actual),'passed':True,'feature_comparisons':comparisons,'timing':timing,'decision':actual['decision']})
    (out/'representative_actual_workflow.json').write_text(json.dumps(first_spec,separators=(',',':'))+'\n')
    report={'version':'w2.pg_native.v1','status':'PASS_LOCAL_SDK_MODEL_PARITY','preregistered_plan_hash':prereg['plan_hash'],
        'library_versions':{n:importlib.metadata.version(n) for n in ('programgarden','programgarden-core','programgarden-finance')},
        'source':prereg['source_study_validation'],'model_cases':72,'fold_timestamps':6,'families':4,'horizons':[5,15,60],
        'final_models_hash_validated':12,'final_models_inferred_on_training_past':0,'feature_cells_compared':feature_cells,
        'max_cfa_absolute_difference':max_cfa_delta,'max_feature_absolute_difference':max_delta,
        'feature_calculation_scope':'COMPLETED_SEGMENT_5M_15M_TECHNICAL_44_PLUS_CFA8_NOT_MACRO_NEWS_DAILY_RECOLLECTION',
        'native_predictions_exact_hash_fraction':1.,'discrete_decisions_exact_fraction':1.,
        'cases':cases,'capabilities':capabilities,'tolerances':TOLERANCES,'code_sha256':hashlib.sha256(code.encode()).hexdigest(),
        'python_version':platform.python_version(),'os':platform.system(),
        'peak_parent_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss if resource else None,
        'peak_completed_children_rss_kib':(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss or None) if resource else None,
        'child_rss_null_means':'NO_COMPLETED_CHILD_HIGH_WATER_MEASUREMENT_NOT_ZERO_MEMORY_USAGE',
        'memory_measurement_scope':'PROCESS_HIGH_WATER_MARK_NOT_HOSTED_LIMIT_OR_ISOLATED_PER_MODEL_ALLOCATION',
        'hosted_verified':False,'hosted_board_status':'BLOCKED_BY_HOST_ACCESS','cloud_status':'CLOUD_HOSTING_PENDING_COUPON',
        'architecture_status':'ARCHITECTURE_DECISION_PENDING','default_runtime':'PYTHON_SHADOW_LOCAL',
        'native_full_stateful_coordinator_verified':False,'independent_forward_observations':0,'approved_models':0,
        'broker_nodes':0,'account_requests':0,'external_orders':0,'execution_permitted':False}
    report['report_hash']=core_digest(report)
    (out/'native_report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report
