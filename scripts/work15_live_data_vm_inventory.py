"""Read-only VM deployment inventory for live market / macro / news feature wiring.

Never contacts external services, exposes secrets, starts services or changes state.
"""
import json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def run():
    home=Path.home()
    units=('work15-ai','work15-shadow-receiver','work15-research-shadow','work15-research-readonly')
    out={'repo':str(ROOT),'services':{},'source_components':{},'local_data':{},'credentials': 'NOT_READ',
         'execution_permitted':False,'inspection_only':True}
    for name in units:
        r=subprocess.run(['systemctl','is-active',name],capture_output=True,text=True,timeout=5)
        out['services'][name]={'systemd_active':r.stdout.strip()=='active','state':r.stdout.strip()}
    files={
        'minute_ws_receiver':'scripts/work15_shadow_receiver.py',
        'macro_news_intake':'scripts/work15_macro_news_intake.py',
        'live_feature_frame':'services/trading/bplus/work15/features.py',
        'frozen_model_inference':'services/trading/bplus/work15/inference.py',
        'service_observation_api':'services/trading/bplus/work15/service.py',
        'research_rest_receiver':'scripts/work15_research_shadow.py'}
    for name,rel in files.items():out['source_components'][name]=(ROOT/rel).is_file()
    for name,p in {
        'work12_news_archive':ROOT/'data/work12/news/history',
        'old_model_bundle':home/'MNQ_Work15_Artifacts/assets',
        'historical_macro':ROOT/'data/raw/alfred',
    }.items():
        out['local_data'][name]={'exists':p.exists(),'number_of_regular_files':sum(x.is_file() for x in p.iterdir()) if p.is_dir() else 0}
    # Check passive process command names, not arguments / env / secret contents.
    r=subprocess.run(['systemctl','list-units','--type=service','--all','--no-legend','--plain'],
        capture_output=True,text=True,timeout=8)
    out['additional_relevant_unit_names']=[
        line.split()[0] for line in r.stdout.splitlines()
        if line.split() and any(q in line.split()[0].lower() for q in ('news','macro','telegram','work15','mnq'))][:40]
    out['conclusion']='LOCAL_PROCESS_AND_FILE_INVENTORY_ONLY; DOES_NOT_PROVE_ACTIVE_DATA_RECEIPT_OR_BROKER_ORDER'
    return out
if __name__=='__main__':print(json.dumps(run(),indent=2))
