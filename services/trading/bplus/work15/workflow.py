"""Only actual registered SDK nodes. Endpoint/token are runtime settings."""
import argparse,json
from pathlib import Path
from ..work13.data import dump

GUARD='''from datetime import datetime, timezone

def execute(data, params, context):
    result = {"ok": False, "status": "BLOCKED", "operational_side": "HOLD", "operational_quantity": 0, "execution_permitted": False, "approved_strategies": 0, "inference_id": None}
    if not isinstance(data, dict) or data.get("http_success") is not True:
        result["reason"] = "HTTP_REQUEST_FAILED"
        return result
    r = data.get("response")
    if not isinstance(r, dict):
        result["reason"] = "RESPONSE_NOT_OBJECT"
        return result
    try:
        at = datetime.fromisoformat(r["generated_at"].replace("Z", "+00:00"))
        until = datetime.fromisoformat(r["valid_until"].replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        if at.tzinfo is None or until.tzinfo is None or at > now or now > until or (now-at).total_seconds() > 30:
            result["reason"] = "STALE_OR_FUTURE_RESPONSE"
            return result
    except Exception:
        result["reason"] = "RESPONSE_TIMESTAMP_INVALID"
        return result
    if r.get("schema_version") != "work15.http.v1" or r.get("execution_permitted") is not False or r.get("approved_strategies") != 0 or r.get("operational_quantity") != 0 or r.get("operational_side") != "HOLD":
        result["reason"] = "ORDER_POLICY_OR_SCHEMA_INVALID"
        return result
    inner = r.get("result")
    if r.get("status") != "INFERRED" or r.get("ready") is not True or not isinstance(inner, dict):
        result["reason"] = "INFERENCE_BLOCKED"
        return result
    if inner.get("execution_permitted") is not False or inner.get("operational_quantity") != 0 or not inner.get("model_hashes") or not inner.get("feature_hash"):
        result["reason"] = "MODEL_PROVENANCE_OR_POLICY_INVALID"
        return result
    pred=inner.get("prediction")
    if not isinstance(pred,list) or len(pred) not in (7,9) or not all(type(v) in (int,float) and v-v==0 for v in pred):
        result["reason"]="INVALID_PREDICTION_VECTOR"
        return result
    if not all(isinstance(h,dict) and isinstance(h.get("sha256"),str) and len(h["sha256"])==64 and all(c in "0123456789abcdef" for c in h["sha256"]) for h in inner["model_hashes"]):
        result["reason"]="INVALID_MODEL_HASH"
        return result
    if inner.get("mode") not in ("REPLAY","SHADOW"):
        result["reason"]="MODE_MISSING"
        return result
    if inner.get("mode")=="SHADOW":
        try:
            end=datetime.fromisoformat(inner["source"]["last_completed_bar_at"].replace("Z","+00:00"))
            decision=datetime.fromisoformat(inner["decision_at"].replace("Z","+00:00"))
            if end>now or decision>now or (now-end).total_seconds()>120 or (now-decision).total_seconds()>120:
                result["reason"]="STALE_SHADOW_MARKET_DATA"
                return result
        except Exception:
            result["reason"]="SHADOW_DATA_TIMESTAMP_INVALID"
            return result
    result.update({"ok": True, "status": "SAFE_RESEARCH_INFERENCE", "inference_id": r["inference_id"], "research_signal": inner.get("research_signal"), "mode": inner.get("mode"), "model_hashes": inner["model_hashes"], "feature_hash": inner["feature_hash"]})
    return result
'''

HEALTH_GUARD='''from datetime import datetime, timezone
def execute(data,params,context):
    out={"ready":False,"status":"BLOCKED","operational_side":"HOLD","operational_quantity":0,"execution_permitted":False}
    if not isinstance(data,dict) or data.get("http_success") is not True:
        return out
    r=data.get("response")
    if not isinstance(r,dict) or r.get("ready") is not True or r.get("execution_permitted") is not False or r.get("approved_strategies") != 0:
        return out
    try:
        at=datetime.fromisoformat(r["generated_at"].replace("Z","+00:00"))
        end=datetime.fromisoformat(r["valid_until"].replace("Z","+00:00"))
        now=datetime.now(timezone.utc)
        if at.tzinfo is None or end.tzinfo is None or at>now or now>end or (now-at).total_seconds()>30:
            return out
    except Exception:
        return out
    out.update({"ready":True,"status":"SERVICE_READY"})
    return out
'''

def build():
    def http(id,path,method='GET',body=None):
        fallback=dict(response=dict(status='BLOCKED',ready=False,operational_side='HOLD',operational_quantity=0,execution_permitted=False,blockers=['API_UNREACHABLE_OR_TIMEOUT']),success=False,status_code=0,error='API_UNREACHABLE_OR_TIMEOUT')
        n=dict(id=id,type='HTTPRequestNode',method=method,url='{{ input.ai_service_base_url }}'+path,credential_id='work15_ai_service',auth_required=True,timeout_seconds=10,resilience={'retry':{'enabled':False},'fallback':{'mode':'default_value','default_value':fallback}})
        if body is not None:n['body']=body
        return n
    def display(id,data):
        if id.startswith('blocked_'):data=dict(status='BLOCKED',operational_side='HOLD',operational_quantity=0,execution_permitted=False,detail=data)
        return dict(id=id,type='SummaryDisplayNode',data=data)
    nodes=[dict(id='start',type='StartNode'),http('health','/health'),dict(id='health_gate',type='IfNode',left='{{ nodes.health.response.ready }}',operator='==',right=True),http('mnq_context','/v1/snapshot'),dict(id='data_gate',type='IfNode',left='{{ nodes.mnq_context.response.ready }}',operator='==',right=True),http('python_infer','/v1/infer','POST',dict(event_id='{{ nodes.mnq_context.response.event_id }}',execution_permitted=False)),dict(id='response_guard',type='CodeNode',code=GUARD,data={'http_success':'{{ nodes.python_infer.success }}','response':'{{ nodes.python_infer.response }}'}),dict(id='safe_gate',type='IfNode',left='{{ nodes.response_guard.result.ok }}',operator='==',right=True),http('virtual_journal','/v1/journal','POST',dict(inference_id='{{ nodes.response_guard.result.inference_id }}',execution_permitted=False)),display('research_output','{{ nodes.virtual_journal.response }}'),display('blocked_health','{{ nodes.health.response }}'),display('blocked_data','{{ nodes.mnq_context.response }}'),display('blocked_response','{{ nodes.response_guard.result }}')]
    nodes.insert(2,dict(id='health_guard',type='CodeNode',code=HEALTH_GUARD,data={'http_success':'{{ nodes.health.success }}','response':'{{ nodes.health.response }}'}))
    next(n for n in nodes if n['id']=='health_gate')['left']='{{ nodes.health_guard.result.ready }}'
    edges=[dict(**{'from':a,'to':b}) for a,b in [('start','health'),('health','health_guard'),('health_guard','health_gate'),('mnq_context','data_gate'),('python_infer','response_guard'),('response_guard','safe_gate'),('virtual_journal','research_output')]]
    for a,yes,no in [('health_gate','mnq_context','blocked_health'),('data_gate','python_infer','blocked_data'),('safe_gate','virtual_journal','blocked_response')]:
        edges.extend([{'from':a,'to':yes,'from_port':'true'},{'from':a,'to':no,'from_port':'false'}])
    return dict(id='work15-purple-external-model-bridge',version='1.0.0',name='Work15 보라색 외부 Python 모델 연구 연결',description='JSON import is the default migration route. SDK validated separately from actual app import. No model install in CodeNode. No orders.',inputs={'ai_service_base_url':{'type':'string','required':True,'description':'실제 배포 HTTPS origin 또는 같은 PC 로컬 SDK 테스트 주소를 런타임에 설정. 비밀/경로/후행 slash 없이. 클라우드에서 localhost 사용 금지.'},'execution_permitted':{'type':'boolean','required':False,'default':False,'description':'실제 주문은 항상 금지. 서버와 CodeNode도 false 강제.'}},nodes=nodes,edges=edges,credentials=[dict(credential_id='work15_ai_service',type='http_bearer',name='Work15 외부 AI 서비스 인증',data=[dict(key='token',value='',type='password',label='서버 WORK15_SERVICE_TOKEN과 동일한 비밀 저장소 값')])],notes=[dict(id='work15_policy',content='execution_permitted=false / approved_strategies=0 / 주문·취소·계좌변경 노드 0개. CodeNode는 응답 검사만 수행. Python 모델과 PIT·FakeBroker·원장은 외부 서비스 책임. 보라색 대상만 가져오기. 파란색/동결 원장 보존. 실제 앱 import NOT_TESTED. 외부 클라우드 배포 BLOCKED.',color=4,width=520,height=260,position={'x':0,'y':-300})],tags=['Work15','RESEARCH_ONLY','NO_ORDERS'])

def validate(spec,out):
    from programgarden import WorkflowExecutor
    from programgarden_core import WorkflowDefinition,NodeTypeRegistry
    WorkflowDefinition.model_validate(spec);r=WorkflowExecutor().validate(spec);registry=NodeTypeRegistry()
    assert all(registry.get_schema(n['type']) is not None for n in spec['nodes'])
    assert all(not any(k in n['type'] for k in ['Order','Account','BrokerNode']) for n in spec['nodes'])
    assert r.is_valid,r.model_dump_json()
    from programgarden_core.code_node import compile_code_node
    assert compile_code_node(GUARD,'response_guard',screen=True).ok
    dump(Path(out)/'sdk_structure_validation.json',dict(status='PASS_LOCAL_SDK_STRUCTURE',sdk_validation=r.model_dump(mode='json'),nodes=len(spec['nodes']),edges=len(spec['edges']),order_nodes=0,contains_endpoint=False,contains_secret=False,app_import='NOT_TESTED',execution_permitted=False))
    schemas={typ:registry.get_schema(typ).model_dump(mode='json') for typ in set(n['type'] for n in spec['nodes'])};dump(Path(out)/'verified_sdk_node_schemas.json',schemas)
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--out',default='work15/deliverables');v=a.parse_args();p=Path(v.out);p.mkdir(parents=True,exist_ok=True);s=build();dump(p/'ProgramGarden_Work13_Work14_Integrated_Workflow.json',s);validate(s,p)
