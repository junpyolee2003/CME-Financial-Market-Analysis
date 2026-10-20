"""Patch an exported EXISTING PG graph; never creates a project or credentials.

Existing research and broker/account references are preserved. Only the old
automatic one-shot STOP edge is gated, to permit a continuing heartbeat.
"""
import argparse,copy,json
from urllib.parse import urlsplit

SIGNAL_GUARD='''from datetime import datetime, timezone
import re
def execute(data, params, context):
    out={"ok":False,"status":"HOLD","reason":"NOT_ORDER_AUTHORIZED","execution_permitted":False}
    r=data.get("signal")
    if not isinstance(r,dict) or data.get("http_success") is not True or data.get("http_code")!=200:return out
    if r.get("status")!="PAPER_ENTRY_READY" or r.get("execution_permitted") is not True or r.get("order_authorized") is not True:return out
    try:
        now=datetime.now(timezone.utc)
        at=datetime.fromisoformat(r["generated_at"]);until=datetime.fromisoformat(r["valid_until"])
        if not at<=now<=until or (now-at).total_seconds()>30:raise ValueError()
        if r["signal"] not in ("BUY","SELL") or type(r["quantity"]) is not int or r["quantity"]<1:raise ValueError()
        if not re.fullmatch("[0-9a-f]{64}",r["command_id"]):raise ValueError()
        if not re.fullmatch(r"MNQ[HMUZ][0-9]{2}",r["contract"]):raise ValueError()
        if r["pg_generation"]!=data["generation"]:raise ValueError()
        for k in ("stop_points","target_points"):
            v=r[k]
            if type(v) not in (int,float) or not 0<v<100000:raise ValueError()
        balance=data["balance"];positions=data["positions"];orders=data["open_orders"]
        if not isinstance(balance,dict) or balance.get("_partial_failure") or balance.get("error"):raise ValueError()
        if not isinstance(positions,list) or positions or not isinstance(orders,list) or orders:raise ValueError()
        c=data["contract_info"]
        if data.get("contract_verified") is not True or c["symbol"]!=r["contract"] or c["exchange"]!="CME" or c["tick_size"]!=0.25:raise ValueError()
        if datetime.fromisoformat(c["last_trading_date"]).date()<=now.date():raise ValueError()
        verified=data.get("buy_capacity_verified") if r["signal"]=="BUY" else data.get("sell_capacity_verified")
        if verified is not True:raise ValueError()
        cap=data["buy_capacity"] if r["signal"]=="BUY" else data["sell_capacity"]
        if type(cap) is not int or cap<r["quantity"]:raise ValueError()
    except Exception:
        out["reason"]="BROKER_DATA_OR_SIGNAL_GUARD_BLOCKED";return out
    out.update(ok=True,status="PAPER_PREFLIGHT_PASSED",command_id=r["command_id"],generation=r["pg_generation"],execution_permitted=r["execution_permitted"])
    return out
'''
CLAIM_GUARD='''from datetime import datetime, timezone
def execute(data, params, context):
    out={"ok":False,"buy":False,"sell":False,"status":"BLOCKED","execution_permitted":False}
    r=data.get("response")
    try:
        if data.get("http_success") is not True or data.get("http_code")!=200 or not isinstance(r,dict):return out
        if r.get("status")!="PAPER_COMMAND_CLAIMED" or r.get("execution_permitted") is not True or r.get("order_authorized") is not True:return out
        now=datetime.now(timezone.utc)
        if now>datetime.fromisoformat(r["claim_expires_at"]):return out
        if r["command_id"]!=data["command_id"] or r["order"]["symbol"]!=data["contract"]:return out
        if r["side"] not in ("BUY","SELL") or r["order"]["exchange"]!="CME" or type(r["order"]["quantity"]) is not int or r["order"]["quantity"]<1 or r["order"]["quantity"]!=data["quantity"]:return out
        p=r["order"]["price"]
        if type(p) not in (int,float) or p<=0 or p*4!=round(p*4):return out
        out.update(ok=True,buy=r["side"]=="BUY",sell=r["side"]=="SELL",status="CLAIM_VALID",execution_permitted=r["execution_permitted"])
    except Exception:return out
    return out
'''

def patch_graph(original):
    g=copy.deepcopy(original);nodes=g['nodes'];edges=g['edges'];by={n['id']:n for n in nodes}
    if 'work15_live_ticks' in by:raise ValueError('OPERATIONS_PATCH_ALREADY_PRESENT')
    required=('work15_demo_broker','work15_ai_signal_read','control_start_guard','control_heartbeat_guard','control_stop')
    if any(k not in by for k in required):raise ValueError('EXISTING_WORK15_GRAPH_REQUIRED')
    broker=by['work15_demo_broker']
    if broker.get('paper_trading') is not True or not broker.get('credential_id'):raise ValueError('EXISTING_DEMO_CREDENTIAL_REQUIRED')
    template=by['work15_ai_signal_read'];origin=urlsplit(template['url'])
    if origin.scheme!='https' or not template.get('credential_id'):raise ValueError('EXISTING_AUTHENTICATED_HTTPS_REQUIRED')
    base=origin.scheme+'://'+origin.netloc
    def node(id,type,x,y,**kw):
        n=dict(id=id,type=type,position=dict(x=x,y=y),**kw);nodes.append(n);return n
    def edge(a,b,port=None):
        e=dict(from_=a,to=b);e['from']=e.pop('from_')
        if port:e['from_port']=port
        edges.append(e)
    def http(id,path,x,y,body=None):
        return node(id,'HTTPRequestNode',x,y,url=base+path,method='POST' if body is not None else 'GET',
            body=body,auth_required=True,credential_id=template['credential_id'],timeout_seconds=10,
            resilience={'retry':{'enabled':False}},customLabel=id)
    sym={'exchange':'CME','symbol':'{{ nodes.work15_ai_signal_read.response.contract }}'}
    http('work15_signal_boot','/v1/programgarden/signal',560,1400)
    node('work15_live_ticks','OverseasFuturesRealMarketDataNode',840,1400,
        symbol={'exchange':'CME','symbol':'{{ nodes.work15_signal_boot.response.contract }}'},stay_connected=True,
        customLabel='DEMO 시세 생존 확인 · AI 입력은 Cloud OVC')
    node('work15_tick_throttle','ThrottleNode',1120,1400,interval_sec=20.,mode='skip',pass_first=False)
    hb=copy.deepcopy(by['control_heartbeat']);hb.update(id='work15_live_heartbeat',position=dict(x=1400,y=1400),customLabel='20초 시세 기반 heartbeat')
    nodes.append(hb)
    hg=copy.deepcopy(by['control_heartbeat_guard']);hg.update(id='work15_live_heartbeat_guard',position=dict(x=1680,y=1400))
    hg['data']={k:v.replace('nodes.control_heartbeat.','nodes.work15_live_heartbeat.') if isinstance(v,str) else v for k,v in hg['data'].items()};nodes.append(hg)
    node('work15_live_hb_gate','IfNode',1960,1400,left='{{ nodes.work15_live_heartbeat_guard.result.ok }}',right=True,operator='==')
    edge('work15_demo_broker','work15_signal_boot');edge('work15_signal_boot','work15_live_ticks')
    edge('work15_live_ticks','work15_tick_throttle');edge('work15_tick_throttle','work15_live_heartbeat')
    edge('work15_live_heartbeat','work15_live_heartbeat_guard');edge('work15_live_heartbeat_guard','work15_live_hb_gate')
    edge('work15_live_hb_gate','work15_ai_signal_read','true')
    # Preserve STOP node and its validation/output. It must not stop every
    # successful status read in a continuing workflow.
    old=[e for e in edges if e['from']=='control_status_guard' and e['to']=='control_stop']
    if len(old)!=1:raise ValueError('EXPECTED_SINGLE_STOP_EDGE_REQUIRED')
    edges.remove(old[0])
    node('work15_explicit_stop_gate','IfNode',2520,840,left=False,right=True,operator='==',
        customLabel='명시 중지 요청 · 기본 OFF',description='앱 Stop은 직접 HTTP 호출이 아님. 수신 heartbeat 중단 후 최대45초 신규진입 만료. Cloud 보호 관리는 지속.')
    edge('control_status_guard','work15_explicit_stop_gate');edge('work15_explicit_stop_gate','control_stop','true')
    node('work15_account','OverseasFuturesAccountNode',2240,1400)
    node('work15_pending','OverseasFuturesOpenOrdersNode',2520,1400)
    node('work15_contract','OverseasFuturesContractInfoNode',2800,1400,symbol=sym)
    node('work15_quote','OverseasFuturesMarketDataNode',3080,1400,symbol=sym)
    for side in ('buy','sell'):
        n=http('work15_capacity_'+side,'/v1/broker/orderable?contract={{ nodes.work15_ai_signal_read.response.contract }}&side='+side.upper(),3360 if side=='buy' else 3640,1400)
        n['customLabel']='SDK 실제 '+side+' 주문 가능 수량'
        n['resilience']['fallback']={'mode':'default_value','default_value':{'success':False,'response':{'verified':False,'quantity':None},'status_code':0}}
    data=dict(signal='{{ nodes.work15_ai_signal_read.response }}',http_success='{{ nodes.work15_ai_signal_read.success }}',http_code='{{ nodes.work15_ai_signal_read.status_code }}',
        generation='{{ nodes.control_start_guard.result.generation }}',balance='{{ nodes.work15_account.balance }}',positions='{{ nodes.work15_account.positions }}',
        open_orders='{{ nodes.work15_pending.open_orders }}',contract_info='{{ nodes.work15_contract.value }}',contract_verified='{{ nodes.work15_contract.verified }}',
        buy_capacity='{{ nodes.work15_capacity_buy.response.quantity }}',sell_capacity='{{ nodes.work15_capacity_sell.response.quantity }}',
        buy_capacity_verified='{{ nodes.work15_capacity_buy.response.verified }}',sell_capacity_verified='{{ nodes.work15_capacity_sell.response.verified }}')
    node('work15_entry_guard','CodeNode',3920,1400,code=SIGNAL_GUARD,data=data)
    node('work15_entry_gate','IfNode',4200,1400,left='{{ nodes.work15_entry_guard.result.ok }}',right=True,operator='==')
    http('work15_command_claim','/v1/programgarden/entry/claim',4480,1400,
        body=dict(command_id='{{ nodes.work15_entry_guard.result.command_id }}',generation='{{ nodes.work15_entry_guard.result.generation }}'))
    node('work15_claim_guard','CodeNode',4760,1400,code=CLAIM_GUARD,data=dict(response='{{ nodes.work15_command_claim.response }}',
        http_success='{{ nodes.work15_command_claim.success }}',http_code='{{ nodes.work15_command_claim.status_code }}',
        command_id='{{ nodes.work15_ai_signal_read.response.command_id }}',contract='{{ nodes.work15_ai_signal_read.response.contract }}',quantity='{{ nodes.work15_ai_signal_read.response.quantity }}'))
    node('work15_buy_gate','IfNode',5040,1400,left='{{ nodes.work15_claim_guard.result.buy }}',right=True,operator='==')
    node('work15_sell_gate','IfNode',5040,1700,left='{{ nodes.work15_claim_guard.result.sell }}',right=True,operator='==')
    for side in ('buy','sell'):
        y=1400 if side=='buy' else 1700
        node('work15_entry_'+side,'OverseasFuturesNewOrderNode',5320,y,side=side,order_type='limit',
            order='{{ nodes.work15_command_claim.response.order }}',expiry_month='{{ nodes.work15_command_claim.response.expiry_month }}',
            resilience={'retry':{'enabled':False}},customLabel='승인·단일 claim 후 MNQ 동적 계약 수 '+side)
        http('work15_ack_'+side,'/v1/programgarden/order-result',5600,y,
            body=dict(command_id='{{ nodes.work15_command_claim.response.command_id }}',result='{{ nodes.work15_entry_'+side+'.result }}'))
    node('work15_hold_view','SummaryDisplayNode',4480,1700,data='{{ nodes.work15_entry_guard.result }}')
    chain=['work15_ai_signal_read','work15_account','work15_pending','work15_contract','work15_quote','work15_capacity_buy','work15_capacity_sell','work15_entry_guard','work15_entry_gate']
    for a,b in zip(chain,chain[1:]):edge(a,b)
    edge('work15_entry_gate','work15_command_claim','true');edge('work15_entry_gate','work15_hold_view','false')
    edge('work15_command_claim','work15_claim_guard');edge('work15_claim_guard','work15_buy_gate');edge('work15_buy_gate','work15_entry_buy','true')
    edge('work15_buy_gate','work15_sell_gate','false');edge('work15_sell_gate','work15_entry_sell','true')
    edge('work15_entry_buy','work15_ack_buy');edge('work15_entry_sell','work15_ack_sell')
    # Persist every execution event BEFORE batching HTTP. Throttle must not
    # discard fills. One durable queue is drained on the 20s heartbeat path.
    node('work15_event_store_init','SQLiteNode',280,1900,db_name='work15_pg_event_outbox.sqlite',storage_scope='shared',
        operation='execute_query',query='CREATE TABLE IF NOT EXISTS work15_events (seq INTEGER PRIMARY KEY AUTOINCREMENT, event_key TEXT UNIQUE NOT NULL, channel TEXT NOT NULL, payload TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0)')
    node('work15_order_events','OverseasFuturesRealOrderEventNode',560,1900,customLabel='실제 LS 주문·체결 이벤트')
    edge('work15_demo_broker','work15_event_store_init');edge('work15_event_store_init','work15_order_events')
    for i,channel in enumerate(('accepted','filled','modified','cancelled','rejected')):
        formatter='''import json
def execute(data,params,context):
    event=data.get("event")
    if not isinstance(event,dict):raise ValueError("BROKER_EVENT_OBJECT_REQUIRED")
    kept=("order_id","symbol","side","quantity","filled_quantity","filled_price","event_type","timestamp","tr_cd","svc_id","order_date","fill_no","fill_time")
    safe={k:event[k] for k in kept if k in event}
    payload=json.dumps(safe,sort_keys=True,separators=(",",":"))
    return {"event_key":params["channel"]+":"+payload,"channel":params["channel"],"payload":payload}
'''
        id='work15_event_'+channel
        node(id,'CodeNode',840+i*280,1900,code=formatter,
            data={'event':'{{ nodes.work15_order_events.'+channel+' }}'},params={'channel':channel})
        node(id+'_persist','SQLiteNode',840+i*280,2100,db_name='work15_pg_event_outbox.sqlite',storage_scope='shared',
            operation='execute_query',query='INSERT OR IGNORE INTO work15_events(event_key,channel,payload) VALUES(:event_key,:channel,:payload)',
            parameters={k:'{{ nodes.'+id+'.result.'+k+' }}' for k in ('event_key','channel','payload')})
        edge('work15_order_events',id,channel);edge(id,id+'_persist')
    # Keep an accepted native order result locally BEFORE its HTTP ACK.
    # A lost HTTP reply is retried from the durable batch, never by reordering.
    for side in ('buy','sell'):
        ack_id='work15_ack_'+side
        old_edge=next(e for e in edges if e['from']=='work15_entry_'+side and e['to']==ack_id)
        edges.remove(old_edge)
        code='''import json
def execute(data,params,context):
    result=data.get("result")
    payload=json.dumps({"command_id":data["command_id"],"result":result},sort_keys=True,separators=(",",":"))
    return {"event_key":"ACK:"+data["command_id"],"channel":"order_result","payload":payload}
'''
        queue=ack_id+'_queue'
        node(queue,'CodeNode',5600,2400 if side=='buy' else 2600,code=code,data={'command_id':'{{ nodes.work15_command_claim.response.command_id }}','result':'{{ nodes.work15_entry_'+side+'.result }}'})
        node(queue+'_persist','SQLiteNode',5880,2400 if side=='buy' else 2600,db_name='work15_pg_event_outbox.sqlite',storage_scope='shared',operation='execute_query',
            query='INSERT OR IGNORE INTO work15_events(event_key,channel,payload) VALUES(:event_key,:channel,:payload)',
            parameters={k:'{{ nodes.'+queue+'.result.'+k+' }}' for k in ('event_key','channel','payload')})
        edge('work15_entry_'+side,queue);edge(queue,queue+'_persist');edge(queue+'_persist',ack_id)
    node('work15_event_outbox_read','SQLiteNode',2240,2100,db_name='work15_pg_event_outbox.sqlite',storage_scope='shared',
        operation='execute_query',query='SELECT seq,channel,payload FROM work15_events WHERE delivered=0 ORDER BY seq LIMIT 20')
    pack='''import json
def execute(data,params,context):
    rows=data.get("rows")
    if not isinstance(rows,list):raise ValueError("EVENT_QUEUE_READ_FAILED")
    return {"ready":bool(rows),"max_seq":max([r["seq"] for r in rows],default=0),"events":[{"channel":r["channel"],"event":json.loads(r["payload"])} for r in rows]}
'''
    node('work15_event_batch','CodeNode',2520,2100,code=pack,data={'rows':'{{ nodes.work15_event_outbox_read.rows }}'})
    node('work15_event_batch_gate','IfNode',2800,2100,left='{{ nodes.work15_event_batch.result.ready }}',right=True,operator='==')
    http('work15_event_upload','/v1/programgarden/broker-events',3080,2100,body={'events':'{{ nodes.work15_event_batch.result.events }}'})
    ack='''def execute(data,params,context):
    r=data.get("response")
    ok=data.get("success") is True and data.get("http_code")==200 and isinstance(r,dict) and r.get("status")=="PG_EVENTS_AUDITED"
    return {"max_seq":data["max_seq"] if ok else 0}
'''
    node('work15_event_upload_guard','CodeNode',3360,2100,code=ack,data={'response':'{{ nodes.work15_event_upload.response }}',
        'success':'{{ nodes.work15_event_upload.success }}','http_code':'{{ nodes.work15_event_upload.status_code }}','max_seq':'{{ nodes.work15_event_batch.result.max_seq }}'})
    node('work15_event_outbox_ack','SQLiteNode',3640,2100,db_name='work15_pg_event_outbox.sqlite',storage_scope='shared',
        operation='execute_query',query='UPDATE work15_events SET delivered=1 WHERE seq<=:max_seq',parameters={'max_seq':'{{ nodes.work15_event_upload_guard.result.max_seq }}'})
    edge('work15_event_store_init','work15_event_outbox_read');edge('work15_tick_throttle','work15_event_outbox_read')
    edge('work15_event_outbox_read','work15_event_batch');edge('work15_event_batch','work15_event_batch_gate')
    edge('work15_event_batch_gate','work15_event_upload','true');edge('work15_event_upload','work15_event_upload_guard')
    edge('work15_event_upload_guard','work15_event_outbox_ack')
    g.setdefault('notes',[]).append(dict(id='work15_operations_policy',color=4,width=720,height=260,
        position=dict(x=2800,y=1900),content='신규 진입 소유자 ProgramGarden / Cloud는 AI·명령 원장·실제 SDK 조회와 보호 청산만 담당. 별도 서명 DEMO 승인 전 모든 주문 차단. ACK≠체결. 실제 TC3 CH01+REST 체결+포지션 대조 후 진입별 보호 기준 고정. 앱 Stop은 heartbeat 중단 후 최대45초 신규진입 차단이며 즉시 서버 stop이 아님. 모델 교체로 기존 보호 기준을 바꾸지 않음. 기존 연구·계좌·대회 연결 보존.'))
    ids={n['id'] for n in nodes}
    if len(ids)!=len(nodes) or any(e['from'] not in ids or e['to'] not in ids for e in edges):raise ValueError('GRAPH_CONNECTION_INVALID')
    for side in ('buy','sell'):
        incoming=[e for e in edges if e['to']=='work15_entry_'+side]
        if incoming!=[dict(**{'from':'work15_'+side+'_gate','to':'work15_entry_'+side},from_port='true')]:raise ValueError('ORDER_MUST_ONLY_DEPEND_ON_ITS_GATE')
    return g

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('input');p.add_argument('output');a=p.parse_args()
    with open(a.input) as f:original=json.load(f)
    result=patch_graph(original)
    with open(a.output,'w') as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps(dict(nodes=len(result['nodes']),edges=len(result['edges']),project_preserved=True,orders_enabled=False)))
