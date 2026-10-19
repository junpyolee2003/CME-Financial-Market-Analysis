#!/usr/bin/env bash
# Install a NEW read-only research API unit only; never restart existing Work15 units.
set -Eeuo pipefail
cd "$(dirname "$0")/.."
P=.venv-work15/bin/python
"$P" -m py_compile scripts/work15_readonly_api.py
"$P" -m unittest tests.test_work15_readonly_api -v
"$P" - <<'PY'
from pathlib import Path
import os,secrets
p=Path.home()/".config/work15/research_read_token"
p.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
os.chmod(p.parent,0o700)
if not p.exists():
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        f.write(secrets.token_urlsafe(48)+"\n")
if not p.is_file() or p.stat().st_mode & 0o077:
    raise SystemExit("TOKEN_FILE_PERMISSIONS_UNSAFE")
print("Private read token present (not displayed)")
PY
sudo install -m 0644 deploy/work15-research-readonly.service /etc/systemd/system/work15-research-readonly.service
sudo systemctl daemon-reload
sudo systemctl enable --now work15-research-readonly.service
"$P" - <<'PY'
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import json,time
url="http://127.0.0.1:8771/v1/research/summary"
for attempt in range(15):
    try:
        urlopen(Request(url),timeout=2)
    except HTTPError as exc:
        if exc.code==401:break
    except OSError:
        pass
    time.sleep(1)
else:raise SystemExit("BLOCKED: research API did not respond 401 unauthenticated")
print("UNAUTHENTICATED_HTTP=401")
token=(Path.home()/".config/work15/research_read_token").read_text().strip()
req=Request(url,headers={"Authorization":"Bearer "+token})
with urlopen(req,timeout=5) as resp:
    r=json.load(resp)
    print(json.dumps({"AUTHENTICATED_HTTP":resp.status,
      "shadow_status":r.get("status"),"observed_at_utc":r.get("observed_at_utc"),
      "execution_permitted":r.get("execution_permitted"),
      "production_ready":r.get("production_ready")},ensure_ascii=False))
    if resp.status!=200 or r.get("execution_permitted") is not False:
        raise SystemExit("BLOCKED_UNSAFE_REPORT")
PY
echo "EXISTING_SHADOW_SERVICE=$(systemctl is-active work15-research-shadow.service)"
echo "NEW_READONLY_SERVICE=$(systemctl is-active work15-research-readonly.service)"
echo "PROGRAMGARDEN_CONNECTION_NOT_YET_ATTESTED"
