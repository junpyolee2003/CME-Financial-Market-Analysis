"""P0 one-shot read-only SHADOW evidence: paths, report schema, recent journal statuses.

No credentials, request messages, market API calls, order operations or restarts.
"""
import json,os,re,subprocess
from datetime import datetime,timezone
from pathlib import Path
UNIT="work15-research-shadow.service"
REL="data/runtime/competition2026/work15_research_shadow.json"
ALLOWED=("status","reason","error_class","history_failure_code","observed_at_utc","model_inference_executed",
 "m15_warmup","research_prediction","prediction_diagnostics","latest_feature_time",
 "candidate_cases","compatible_cases","case_status_counts","stable_reread_bars",
 "in_memory_bridge_bars","terminal_recheck_verified","execution_permitted")
def command(*args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=12,check=False)
    return p.stdout.strip() if p.returncode==0 else ""
def safe_report(path):
    try:
        s=path.stat()
        if s.st_size>1048576:return {"path":str(path),"status":"OVERSIZED"}
        obj=json.loads(path.read_text())
        if not isinstance(obj,dict):return {"path":str(path),"status":"INVALID_TYPE"}
        values={k:obj[k] for k in ALLOWED if k in obj}
        # Don't print predictions or arbitrary nested diagnostic messages.
        for k in ("research_prediction","prediction_diagnostics","case_status_counts","m15_warmup"):
            if k in values:
                value=values[k]
                values[k+"_present"]=value is not None
                values[k+"_type"]=type(value).__name__
                if k=="m15_warmup" and isinstance(value,dict):
                    values[k+"_keys"]=sorted(value)[:20]
                    values[k+"_safe_counts"]={n:value[n] for n in ("continuous_complete_m15_bars","required_complete_m15_bars","additional_complete_m15_bars","minimum_contiguous_minutes_remaining","last_complete_m15_at","status") if n in value and isinstance(value[n],(int,float,str,type(None)))}
                del values[k]
        values["path"]=str(path)
        values["modified_utc"]=datetime.fromtimestamp(s.st_mtime,timezone.utc).isoformat()
        values["age_seconds"]=round(datetime.now(timezone.utc).timestamp()-s.st_mtime)
        return values
    except (OSError,ValueError,TypeError) as e:
        return {"path":str(path),"status":"UNREADABLE","error_class":type(e).__name__}
def analyze_logs(raw):
    out=[]
    for line in raw.splitlines():
        try:
            message=json.loads(line).get("MESSAGE","")
            data=json.loads(message)
            if not isinstance(data,dict):continue
            entry={k:data[k] for k in ("status","reason","error_class","history_failure_code","observed_at_utc") if k in data and isinstance(data[k],(str,int,bool,type(None)))}
            if entry:out.append(entry)
        except (ValueError,TypeError,AttributeError):continue
    return out[-8:]
def main():
    cwd=Path.cwd().resolve()
    wd=command("systemctl","show",UNIT,"--property=WorkingDirectory","--value")
    candidates=[cwd/REL]
    if wd and Path(wd).is_absolute() and Path(wd)!=cwd:candidates.append(Path(wd)/REL)
    pids=command("systemctl","show",UNIT,"--property=MainPID","--value")
    pid=int(pids) if pids.isdigit() else 0
    proc_cwd=None
    if pid>0:
        try:
            proc_cwd=Path(os.readlink(f"/proc/{pid}/cwd"))
            if proc_cwd/REL not in candidates:candidates.append(proc_cwd/REL)
        except OSError:pass
    raw=command("journalctl","-u",UNIT,"-n","60","--no-pager","--output=json")
    print(json.dumps({"status":"P0_SHADOW_READONLY_DIAG",
      "service_active":command("systemctl","is-active",UNIT),
      "service_main_pid_present":pid>0,
      "service_cwd":str(proc_cwd) if proc_cwd else None,
      "reports":[safe_report(p) for p in candidates],
      "recent_structured_journal":analyze_logs(raw),
      "interpretation":"journal+report are evidence only; inference success needs an explicit successful decision and model provenance",
      "network_calls":0,"orders_sent":0,"execution_permitted":False
    },indent=2,ensure_ascii=False))
if __name__=="__main__":main()
