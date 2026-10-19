#!/usr/bin/env bash
# Work15 Step 3: one consolidated check + narrowly scoped service deployment.
# No broker requests, no order attempts, no OAuth or account rechecks.
set -euo pipefail
cd "$(dirname "$0")/.."
python_bin="${WORK15_PYTHON:-.venv-work15/bin/python}"
unit=work15-ai.service
port="${WORK15_CONTROL_PORT:-8765}"
printf '[step3] git=%s\n' "$(git rev-parse --short HEAD)"
echo '[step3] one offline acceptance batch'
"$python_bin" -m compileall -q \
 services/trading/bplus/work15/pg_control_lease.py \
 services/trading/bplus/work15/service.py \
 tests/test_work15_pg_control_lease.py
"$python_bin" -m unittest -v tests.test_work15_pg_control_lease
"$python_bin" - <<'PY'
from pathlib import Path
s=Path('services/trading/bplus/work15/service.py').read_text()
for p in ('/v1/control/status','/v1/control/start','/v1/control/heartbeat','/v1/control/stop'):
    assert p in s,p
print('[step3] all four control routes present in checked-out source')
PY
echo '[step3] pre-deployment systemd metadata (no secrets)'
if ! systemctl list-unit-files --no-legend "$unit" 2>/dev/null | grep -q "^$unit "; then
 echo 'BLOCKED: expected systemd unit work15-ai.service not found; not restarting arbitrary units'
 exit 2
fi
printf '[step3] unit-before=%s\n' "$(systemctl is-active "$unit" || true)"
# Enable the one scoped deployment only after offline validation.
if [ "${WORK15_DEPLOY_RESTART:-0}" = 1 ]; then
  if sudo -n systemctl restart "$unit"; then
    echo '[step3] restarted work15-ai ONLY; no LS order service restart'
  else
    echo 'BLOCKED: no noninteractive sudo authority to restart work15-ai; use Work/cloud operator permissions'
    exit 3
  fi
else
  echo '[step3] deployment not requested; existing service remains unchanged'
fi
printf '[step3] unit-after=%s\n' "$(systemctl is-active "$unit" || true)"
echo '[step3] loopback service response (headers excluded)'
"$python_bin" - "$port" <<'PY'
import json,os,sys,urllib.error,urllib.request
port=int(sys.argv[1])
base=f'http://127.0.0.1:{port}'
token=os.environ.get('WORK15_SERVICE_TOKEN','')
def request(path, method='GET', data=None):
    headers={}
    if token:headers['Authorization']='Bearer '+token
    if data is not None:headers['Content-Type']='application/json'
    req=urllib.request.Request(base+path,method=method,headers=headers,
        data=json.dumps(data).encode() if data is not None else None)
    try:
        with urllib.request.urlopen(req,timeout=10) as f:
            return f.status,json.loads(f.read(500000))
    except urllib.error.HTTPError as e:
        try:payload=json.loads(e.read(500000))
        except Exception:payload={}
        return e.code,payload
    except Exception as e:
        print('BLOCKED: LOOPBACK_UNREACHABLE',type(e).__name__)
        sys.exit(5)
code,body=request('/v1/control/status')
print('[step3] control-status HTTP',code)
if not token:
    if code==401:
        print('BLOCKED: token is not exported in SSH shell, so authenticated route verification not possible. Do not print or copy a token here.')
    else:
        print('BLOCKED: unexpected unauthenticated response',code)
    sys.exit(4)
if code!=200 or body.get('status')!='CONTROL_STATUS':
    print('BLOCKED: control route missing or not returning expected contract',
        code,body.get('status'),body.get('blockers'))
    sys.exit(6)
control=body.get('control',{})
print('[step3] control-status:',control.get('status'),
      'generation:',control.get('generation'),
      'broker-enabled:',control.get('broker_execution_permitted'))
print('[step3] PROGRAMGARDEN_CONTROL_GET_VERIFIED')
# Never POST start in acceptance: it would change a real ProgramGarden lease
# and could conflict with the saved v3 workflow.
PY
echo '[step3] no POST start/stop, no broker order, no account calls'
echo 'WORK15_STEP3_INTEGRATED_ACCEPTANCE_DONE'
