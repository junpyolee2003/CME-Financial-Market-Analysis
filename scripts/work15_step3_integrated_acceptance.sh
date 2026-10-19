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
echo '[step3] service process and listening sockets (no environment secrets)'
systemctl show "$unit" --property=MainPID --property=ActiveState --property=SubState --no-pager
main_pid="$(systemctl show "$unit" --value --property=MainPID)"
if [ "$main_pid" = 0 ] || [ -z "$main_pid" ]; then
 echo 'BLOCKED: service has no running main PID'
 journalctl -u "$unit" -n 12 --no-pager -o cat | sed -E 's/(Bearer +)[A-Za-z0-9._~-]+/\1[REDACTED]/g' | tail -12
 exit 7
fi
# Do not print ExecStart, Environment, full process args, or raw journal: they may contain secrets.
echo '[step3] checking configured loopback ports without assuming 8765'
export WORK15_MAIN_PID="$main_pid"
"$python_bin" <<'PY'
import os,socket
pid=os.environ['WORK15_MAIN_PID']
try:
    with open('/proc/'+pid+'/net/tcp') as f:
        rows=f.readlines()[1:]
    ports=set()
    for row in rows:
        parts=row.split()
        if parts[3]=='0A':
            addr,port=parts[1].split(':')
            if addr in ('0100007F','00000000'):
                ports.add(int(port,16))
    print('[step3] listening TCP ports visible in service namespace:',sorted(ports))
except (OSError,ValueError):
    print('[step3] listening port discovery unavailable')
PY
echo '[step3] bounded reachability checks, including auth-only HTTP 401'
"$python_bin" - "$port" <<'PY'
import os,sys,time,urllib.error,urllib.request
port=int(sys.argv[1])
ports=list(dict.fromkeys([port,8000,8080,8765]))
for attempt in range(5):
    results=[]
    for p in ports:
        try:
            req=urllib.request.Request(f'http://127.0.0.1:{p}/v1/control/status')
            with urllib.request.urlopen(req,timeout=2) as r:
                results.append((p,r.status))
        except urllib.error.HTTPError as e:
            results.append((p,e.code))
        except Exception as e:
            results.append((p,type(e).__name__))
    if any(status in (200,401,404) for p,status in results):
        break
    time.sleep(2)
for p,status in results:
    print('[step3] local',p,'=>',status)
if any(status==401 for p,status in results):
    print('[step3] SERVICE_REACHABLE_AUTH_REQUIRED; token not displayed')
elif any(status==200 for p,status in results):
    print('[step3] ROUTE_REACHABLE; inspect access policy')
elif any(status==404 for p,status in results):
    print('[step3] SERVICE_REACHABLE_CONTROL_ROUTE_ABSENT_OR_WRONG_APP')
else:
    print('[step3] BLOCKED: no HTTP response from candidate ports; inspect deployment port/bind/startup log as one issue')
    sys.exit(5)
PY
echo '[step3] no broker order, no account/OAuth calls'
echo 'WORK15_STEP3_DIAGNOSTIC_BATCH_DONE'
