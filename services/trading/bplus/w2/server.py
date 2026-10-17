"""Authenticated loopback-only JSON RPC around the existing locked engine.

This is an offline hybrid integration surface, never an LS/broker gateway.
The capability is a local ephemeral QA secret, never a broker/account key.
"""
from dataclasses import asdict
from datetime import datetime
import hmac
import ipaddress
import json
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from ..market import Frame,Layer,PriceBridge
from ...core import Bar
from ..w1.contracts import timestamp

MAX_BODY=8*1024*1024
_ALLOWED={'frames','layers','bridge','regime','forecast','forecasts','candidates','candidate','behavior','fill_limit','early_exit_event','event_reaction'}


def context_to_wire(context):
    def convert(value):
        if isinstance(value,datetime):return value.isoformat()
        if hasattr(value,'__dataclass_fields__'):return convert(asdict(value))
        if isinstance(value,dict):return {k:convert(v) for k,v in value.items()}
        if isinstance(value,(list,tuple)):return [convert(v) for v in value]
        return value
    return convert(context)


def context_from_wire(context,role):
    if not isinstance(context,dict) or set(context)-_ALLOWED:raise ValueError('W2_CONTEXT_FIELDS')
    result=dict(context)
    if 'frames' in result:
        frames={}
        for name,payload in result['frames'].items():
            if not isinstance(payload,dict) or len(payload.get('bars',[]))>1000:raise ValueError('W2_FRAME_SIZE')
            payload=dict(payload);bars=[]
            for value in payload.pop('bars',[]):
                value=dict(value);value['close_time']=timestamp(value['close_time']);bars.append(Bar(**value))
            frames[name]=Frame(bars=tuple(bars),**payload)
        result['frames']=frames
    if 'layers' in result:result['layers']={name:Layer(**payload) for name,payload in result['layers'].items()}
    if result.get('bridge') is not None:result['bridge']=PriceBridge(**result['bridge'])
    return result


class LoopbackServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False
    def __init__(self,address,runtime,*,capability,snapshot_root=None):
        host,port=address
        try:local=ipaddress.ip_address(host).is_loopback
        except ValueError:local=False
        if not local:raise ValueError('W2_LOOPBACK_BIND_ONLY')
        if not isinstance(capability,str) or len(capability)<32:raise ValueError('W2_EPHEMERAL_LOCAL_CAPABILITY_REQUIRED')
        self.runtime=runtime;self.capability=capability;self.snapshot_root=snapshot_root
        super().__init__(address,Handler)


class Handler(BaseHTTPRequestHandler):
    server_version='W2OfflineHybrid/1'
    def log_message(self,*args):pass
    def do_GET(self):
        self.send_response(405);self.end_headers()
    def do_POST(self):
        if self.path!='/w2/v1':return self._reply(404,{'error':'W2_PATH'})
        capability=self.headers.get('X-W2-Local-Capability','')
        if not hmac.compare_digest(capability,self.server.capability):return self._reply(403,{'error':'W2_LOCAL_CAPABILITY'})
        try:
            if self.headers.get('Content-Type')!='application/json':raise ValueError('W2_JSON_CONTENT_TYPE')
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=MAX_BODY:raise ValueError('W2_REQUEST_SIZE')
            data=json.loads(self.rfile.read(size))
            result=self.server.runtime.dispatch(data,snapshot_root=self.server.snapshot_root)
            self._reply(200,result)
        except (ValueError,TypeError,KeyError,json.JSONDecodeError) as exc:self._reply(400,{'error':str(exc),'execution_permitted':False})
        except Exception:
            # Do not echo paths, capabilities, tracebacks or arbitrary input.
            self._reply(503,{'error':'W2_RUNTIME_BLOCKED_REVIEW_REQUIRED','execution_permitted':False})
    def _reply(self,status,payload):
        raw=json.dumps(payload,sort_keys=True,allow_nan=False).encode()
        self.send_response(status);self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
