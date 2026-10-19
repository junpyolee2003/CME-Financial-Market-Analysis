#!/usr/bin/env bash
# Existing VM only: patch deployment and one authenticated runtime observation.
# Never logs tokens, clears circuit state, sends orders, or starts a new worker.
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(git branch --show-current)" = work15-programgarden-model-inference-20261018
PY="${WORK15_PYTHON:-.venv-work15/bin/python}"
"$PY" -m unittest -q tests.test_work15_signal_service_regression tests.test_work15_release_and_risk_pins
sudo -n systemctl restart work15-ai.service
systemctl is-active --quiet work15-ai.service
# Existing startup includes frozen-model integrity checking. Wait only for
# readiness, never repeatedly call signal or any broker endpoint.
sudo -n "$PY" - <<'PY'
import json, pathlib, subprocess, time, urllib.request, urllib.error
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
client=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
def output(*args):
    return subprocess.run(args,capture_output=True,text=True,timeout=10).stdout.strip()
pid=output('systemctl','show','work15-ai','--value','--property=MainPID')
if not pid.isdigit() or int(pid)==0:raise SystemExit('AI_PROCESS_NOT_AVAILABLE')
items=pathlib.Path('/proc/'+pid+'/environ').read_bytes().split(b'\0')
token=next((v.split(b'=',1)[1].decode() for v in items if v.startswith(b'WORK15_SERVICE_TOKEN=')),'')
if not token:raise SystemExit('RUNNING_SERVICE_TOKEN_MISSING')
def get(route):
    request=urllib.request.Request('http://127.0.0.1:8765'+route,
        headers={'Authorization':'Bearer '+token})
    with client.open(request,timeout=4) as response:return response.status,json.load(response)
for attempt in range(20):
    try:
        get('/health');break
    except (urllib.error.URLError,TimeoutError):
        if attempt==19:raise SystemExit('AI_HTTP_STARTUP_NOT_READY')
        time.sleep(1)
for unit in ('work15-ai','work15-shadow-receiver','work15-research-shadow','work15-research-readonly'):
    print('SERVICE',unit,output('systemctl','is-active',unit))
allowed=('status','signal','reason','blockers','operational_bar_count','inference_present',
    'accepted_production_observations_present','accepted_mnq_bars_fresh',
    'broker_evidence_provider','protective_exit_executor','model_release_id',
    'model_release_status','circuit_state','execution_permitted','order_authorized')
for route in ('/v1/operations/status','/v1/programgarden/diagnostics','/v1/programgarden/signal'):
    try:
        status,data=get(route)
        safe={k:data[k] for k in allowed if k in data}
        market=data.get('matched_market',{})
        safe['market']={k:market[k] for k in ('status','matched_minutes','last_bar_age_seconds') if k in market}
        print(route,'HTTP',status,json.dumps(safe))
    except urllib.error.HTTPError as e:print(route,'HTTP',e.code)
    except Exception as e:print(route,'ERROR_CLASS',type(e).__name__)
# Only already-emitted receiver classifications, never raw broker payloads.
raw=output('journalctl','-u','work15-shadow-receiver','-n','30','-o','cat','--no-pager')
for line in raw.splitlines():
    try:r=json.loads(line)
    except ValueError:continue
    if not isinstance(r,dict):continue
    safe={k:r[k] for k in ('event','status','reason','error_class','contract') if k in r}
    if safe:print('RECEIVER',json.dumps(safe))
print('ORDERS_SENT_BY_DEPLOYMENT=0; EXISTING_CIRCUIT_NOT_RESET')
PY
