"""Read-only local inventory of Gold Telegram ingestion deployment alongside Work15.

Does not inspect environment secrets, Telegram sessions, DB contents or perform logins.
"""
import json,subprocess
from pathlib import Path

def main():
    home=Path.home()
    roots=[home/'CME-Financial-Market-Analysis/macro-terminal',
           home/'macro-terminal',home/'MNQ_Work15_Artifacts/macro-terminal']
    names=['telegram','macro-terminal','gold','work15']
    units=subprocess.run(['systemctl','list-units','--type=service','--all','--plain','--no-legend'],
        capture_output=True,text=True,timeout=10)
    services=sorted({line.split()[0] for line in units.stdout.splitlines()
                     if line.split() and any(x in line.split()[0].lower() for x in names)})
    processes=subprocess.run(['ps','-eo','comm='],capture_output=True,text=True,timeout=8)
    counts={x:sum(x in p.lower() for p in processes.stdout.splitlines()) for x in ('python','node','redis','postgres')}
    return {'gold_local_code_paths':[{'path':str(p),'exists':p.is_dir()} for p in roots],
      'candidate_systemd_units':services,'process_name_counts_only':counts,
      'telegram_source_active':'NOT_PROVEN_BY_THIS_READ_ONLY_AUDIT',
      'gold_news_w15_delivery':'NOT_PROVEN_BY_THIS_READ_ONLY_AUDIT',
      'note':'Railway and remote Gold deploys cannot be verified through VM filesystem',
      'execution_permitted':False}
if __name__=='__main__':print(json.dumps(main(),indent=2))
