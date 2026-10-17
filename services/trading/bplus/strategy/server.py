"""Loopback research-only strategy port; no source login or account gateway."""
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
import hmac
import ipaddress
import json


class StrategyServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False
    def __init__(self,address,strategy,*,capability,news_provider=None):
        if not ipaddress.ip_address(address[0]).is_loopback or len(capability)<32:
            raise ValueError('LOCAL_STRATEGY_CAPABILITY_REQUIRED')
        self.strategy=strategy;self.capability=capability;self.news_provider=news_provider
        super().__init__(address,Handler)


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def reply(self,code,data):
        body=json.dumps(data,sort_keys=True,allow_nan=False).encode()
        self.send_response(code);self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def do_POST(self):
        if self.path!='/strategy/v1/step':return self.reply(404,{'error':'UNKNOWN_PORT'})
        if not hmac.compare_digest(self.headers.get('X-MNQ-Local-Capability',''),self.server.capability):
            return self.reply(403,{'error':'LOCAL_CAPABILITY_REQUIRED'})
        try:
            n=int(self.headers.get('Content-Length','0'))
            if self.headers.get('Content-Type','').split(';')[0]!='application/json' or not 0<n<=1024*1024:
                raise ValueError('BOUNDED_JSON_REQUIRED')
            data=json.loads(self.rfile.read(n))
            if set(data)-{'completed_bar','news_snapshot','state','external_features'}:raise ValueError('UNKNOWN_INPUT')
            news=data.get('news_snapshot')
            if news is None and self.server.news_provider:
                try:news=self.server.news_provider()
                except Exception:news={'state':'SOURCE_ERROR','events':[]}
            result=self.server.strategy.step(data['completed_bar'],news,state=data.get('state'),external_features=data.get('external_features'))
            return self.reply(200,result)
        except (ValueError,TypeError,KeyError,json.JSONDecodeError):
            return self.reply(400,{'error':'INVALID_INPUT_OR_STATE','execution_permitted':False})
        except Exception:
            return self.reply(503,{'error':'LOCAL_STRATEGY_BLOCKED_NO_REPAIR','execution_permitted':False})


def output_contract(data):
    """Small CodeNode validator/projection; state/ML/risk run in the sidecar."""
    if isinstance(data,str):
        import json
        data=json.loads(data)
    if data.get('execution_permitted') is not False or data.get('decision') not in ('LONG','SHORT','HOLD'):
        raise ValueError('RESEARCH_DECISION_CONTRACT_REQUIRED')
    for name in ('contract','bar_time','version','model_version','risk_blockers','state_hash'):
        if name not in data:raise ValueError('INCOMPLETE_STRATEGY_OUTPUT')
    return data
