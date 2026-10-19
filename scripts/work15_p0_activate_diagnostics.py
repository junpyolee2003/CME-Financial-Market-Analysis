"""Operator-invoked P0 diagnostics activation for the SHADOW service only.

Will not touch LS accounts, Work15 frozen artifacts, ledger, or P2 engine.
Explicit --restart performs one bounded systemd restart; defaults to audit.
No raw journal text, service environment or tokens printed.
"""
from __future__ import annotations
import argparse,json,subprocess
from pathlib import Path
UNIT="work15-research-shadow.service"

def invoke(args,timeout=20):
    return subprocess.run(args,capture_output=True,text=True,timeout=timeout,check=False)

def activate(restart=False, runner=invoke):
    root=Path(__file__).resolve().parents[1]
    expected=root/"scripts/work15_research_shadow.py"
    src=expected.read_text(encoding="utf-8")
    if "history_failure_code" not in src or "safe_failure_reason" not in src:
        return {"status":"BLOCKED_DIAGNOSTIC_SOURCE_MISSING","restart_attempted":False}
    pid=runner(["systemctl","show",UNIT,"--property=MainPID","--value"]).stdout.strip()
    before_pid=int(pid) if pid.isdigit() else 0
    execstart=runner(["systemctl","show",UNIT,"--property=ExecStart","--value"]).stdout
    # Read only the service unit command; never print it (may contain secrets).
    if ("scripts/work15_research_shadow.py" not in execstart
            and "scripts.work15_research_shadow" not in execstart):
        return {"status":"BLOCKED_UNMATCHED_SERVICE_CODE","restart_attempted":False}
    if not restart:
        return {"status":"RESTART_READY_OPERATOR_CONFIRMATION_REQUIRED",
                "running_pid_present":before_pid>0,"restart_attempted":False,
                "orders_sent":0,"execution_permitted":False}
    try:
        action=runner(["sudo","-n","systemctl","restart",UNIT],timeout=35)
    except (OSError,subprocess.TimeoutExpired):
        return {"status":"RESTART_FAILED_OR_UNAVAILABLE","restart_attempted":True,
                "orders_sent":0,"execution_permitted":False}
    state=runner(["systemctl","is-active",UNIT]).stdout.strip()
    pid=runner(["systemctl","show",UNIT,"--property=MainPID","--value"]).stdout.strip()
    after_pid=int(pid) if pid.isdigit() else 0
    return {"status":"SHADOW_RESTARTED_WAIT_FOR_NEXT_RESEARCH_CYCLE"
                 if action.returncode==0 and state=="active" and after_pid>0
                 else "SHADOW_RESTART_UNVERIFIED",
            "service_active":state=="active","pid_changed":bool(after_pid and after_pid!=before_pid),
            "restart_attempted":True,"orders_sent":0,"execution_permitted":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--restart-shadow",action="store_true")
    a=p.parse_args()
    try:r=activate(a.restart_shadow)
    except Exception as e:r={"status":"BLOCKED_DIAGNOSTIC_ACTIVATION_ERROR",
      "error_class":type(e).__name__,"orders_sent":0,"execution_permitted":False}
    print(json.dumps(r,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
