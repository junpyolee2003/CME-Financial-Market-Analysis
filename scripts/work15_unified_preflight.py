"""Work15 unified read-only deployment prerequisite audit.

No secret values, network requests, collectors, model fitting, or order actions.
Local VS Code secrets are not accessible to a Google Cloud VM automatically.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path

CREDENTIALS=("FRED_API_KEY","EODHD_API_KEY")
FILES={
 "fred_calendar":"data/raw/alfred/release_calendar.csv",
 "alfred_config":"config/alfred_calendar_v1.yaml",
 "market_config":"config/market_inputs_v1.yaml",
 "macro_observations":"data/runtime/competition2026/work15_macro.jsonl",
 "news_observations":"data/runtime/competition2026/work15_news.jsonl",
 "research_report":"data/runtime/competition2026/work15_research_shadow.json",
}
SCRIPTS=("scripts/update_alfred_calendar.py","scripts/update_market_inputs.py",
         "scripts/work15_macro_news_intake.py","scripts/work15_pit_join_audit.py",
         "scripts/work15_research_shadow.py")

def audit(root,env=None):
    root=Path(root).resolve()
    env=os.environ if env is None else env
    # Report presence only; never echo a credential or path outside the project.
    credentials={name:bool(env.get(name,"").strip()) for name in CREDENTIALS}
    inventory={}
    for name,rel in FILES.items():
        p=root/rel
        inventory[name]={"exists":p.is_file(),"bytes":p.stat().st_size if p.is_file() else None}
    scripts={name:(root/name).is_file() for name in SCRIPTS}
    blockers=[]
    if not credentials["FRED_API_KEY"]:blockers.append("FRED_KEY_NOT_AVAILABLE_ON_VM")
    if not credentials["EODHD_API_KEY"]:blockers.append("EODHD_KEY_NOT_AVAILABLE_ON_VM")
    if not inventory["macro_observations"]["exists"]:blockers.append("NO_LIVE_MACRO_OBSERVATIONS")
    if not inventory["news_observations"]["exists"]:blockers.append("NO_LIVE_NEWS_OBSERVATIONS")
    if not inventory["fred_calendar"]["exists"]:blockers.append("MISSING_FROZEN_ALFRED_CALENDAR")
    for name,exists in scripts.items():
        if not exists:blockers.append("MISSING_COLLECTOR_SCRIPT:"+name)
    blockers.extend(("MACRO_RELEASE_TIMES_NOT_ATTESTED","NEWS_SOURCE_AND_RECEIPT_NOT_ATTESTED",
                     "MULTISOURCE_MODEL_INPUT_AND_SHADOW_INFERENCE_NOT_VERIFIED"))
    return {"status":"WORK15_UNIFIED_PREFLIGHT_RESEARCH_ONLY",
            "vm_credentials_configured":credentials,
            "file_inventory":inventory,"existing_scripts":scripts,
            "blockers":blockers,"readiness_to_ingest_all_sources":False,
            "production_ready":False,"execution_permitted":False,
            "model_inference_executed":False,
            "notes":["This check has no network calls; provider entitlement requires separate authenticated test.",
                     "Frozen historical calendar does not prove live macro collection.",
                     "VS Code local .env is not automatically present on the VM.",
                     "Never commit, paste or print API key values."]}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",default=".")
    p.add_argument("--env-file",default=".env")
    a=p.parse_args()
    root=Path(a.root).resolve()
    env_file=Path(a.env_file)
    if not env_file.is_absolute():env_file=root/env_file
    if env_file.is_file():
        from src.operations.market_inputs import load_env_file
        load_env_file(env_file)
    print(json.dumps(audit(root),ensure_ascii=False,indent=2))

if __name__=="__main__":main()
