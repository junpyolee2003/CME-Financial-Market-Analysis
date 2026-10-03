#!/usr/bin/env python3
"""Optional real FRED/EIA smoke; never prints credential values."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from services.runtime.store import RuntimeStateStore
from services.runtime.update_manager import UpdateManager


def main() -> int:
    manager=UpdateManager(); output=[]
    checks=[("FRED","FRED_API_KEY",lambda:manager.update_fred(["DFF"])),("EIA","EIA_API_KEY",lambda:manager.update_eia(["NG_STORAGE"]))]
    for provider,variable,run in checks:
        if not os.getenv(variable):
            output.append({"provider":provider,"request_success":False,"status":"NOT_RUN_CREDENTIAL_NOT_CONFIGURED","latest_observation_timestamp":None,"runtime_store_updated":False,"freshness_result":"UNAVAILABLE"})
            continue
        result=run()[0]; stored=RuntimeStateStore().read(provider.lower(),result["dataset_id"])
        output.append({"provider":provider,"request_success":result["status"]=="SUCCESS","status":result["status"],
            "latest_observation_timestamp":(stored or {}).get("latest_observation_date") or (stored or {}).get("latest_observation_period"),
            "runtime_store_updated":bool(stored),"freshness_result":"CURRENT_SCHEDULED" if stored else "UNAVAILABLE"})
    print(json.dumps({"secrets_exposed":False,"results":output},ensure_ascii=False,indent=2))
    return 0 if all(item["request_success"] for item in output) else 1


if __name__=="__main__": raise SystemExit(main())
