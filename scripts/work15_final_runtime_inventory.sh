#!/usr/bin/env bash
# Work15 ONE-PASS VM deployment inventory. READ ONLY. NO SDK/OAuth/account/order calls.
set -euo pipefail
cd "$(dirname "$0")/.."
echo "=== WORK15 SINGLE VM RUNTIME INVENTORY ==="
echo "SOURCE: $(git branch --show-current) $(git rev-parse --short HEAD)"
echo "UTC: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "=== SYSTEMD UNITS ==="
for u in work15-ai work15-shadow-receiver work15-research-shadow work15-research-readonly; do
  echo "UNIT=$u active=$(systemctl is-active "$u" 2>/dev/null || true) enabled=$(systemctl is-enabled "$u" 2>/dev/null || true)"
  systemctl show "$u" --property=MainPID --property=SubState --no-pager 2>/dev/null || true
done
echo "=== SAFE ENTRYPOINT INSPECTION (NO ARGS, ENV, CREDENTIALS) ==="
python3 - <<'PY'
import os, pathlib
for name in ('work15-ai','work15-shadow-receiver','work15-research-shadow','work15-research-readonly'):
    import subprocess
    p=subprocess.run(['systemctl','show',name,'--value','--property=MainPID'],capture_output=True,text=True)
    pid=p.stdout.strip()
    if not pid.isdigit() or int(pid)==0:
        print(name,'PROCESS_NOT_RUNNING');continue
    try:
        exe=os.readlink('/proc/'+pid+'/exe')
        cwd=os.readlink('/proc/'+pid+'/cwd')
        cmd=pathlib.Path('/proc/'+pid+'/cmdline').read_bytes().split(b'\x00')
        modules=[]
        for i,x in enumerate(cmd):
            if x==b'-m' and i+1<len(cmd):
                m=cmd[i+1].decode('utf-8','replace')
                if m.startswith('services.') or m.startswith('scripts.'):modules.append(m[:140])
        print(name,'exe_name=',pathlib.Path(exe).name,'cwd_in_repo=',cwd.endswith('CME-Financial-Market-Analysis'),'python_modules=',modules)
    except (OSError,PermissionError):
        print(name,'PROCESS_INFO_UNAVAILABLE')
PY
echo "=== NO AUTHENTICATED API REQUESTS; PORT CHECK ONLY ==="
python3 - <<'PY'
import urllib.request,urllib.error
for port in (8765,):
    try:
        urllib.request.urlopen('http://127.0.0.1:%d/v1/operations/status'%port,timeout=4)
        print('operations_status_http_200')
    except urllib.error.HTTPError as e:
        print('operations_status_http',e.code)
    except Exception as e:
        print('operations_status_transport',type(e).__name__)
PY
echo "=== SOURCE WIRING ==="
python3 - <<'PY'
from pathlib import Path
base=Path('services/trading/bplus/work15')
for filename in ('service.py','cloud_order_loop.py','execution_coordinator.py','protective_supervision.py','ls_demo_sdk_adapter.py'):
    p=base/filename
    print(filename,'PRESENT' if p.exists() else 'MISSING')
print('NO_ORDER_OR_ACCOUNT_CALLS; NO_SERVICE_RESTARTS; NO_SECRET_VALUES')
PY
echo "WORK15_VM_RUNTIME_INVENTORY_COMPLETE"
