"""Source-aware scheduler; cadence is intentionally no faster than source updates."""
from __future__ import annotations

import argparse
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime,timezone

from .update_manager import UpdateManager


@dataclass(frozen=True)
class Schedule:
    provider: str
    interval_seconds: int

SCHEDULES={"calendar":Schedule("calendar",3600),"market":Schedule("market",900),"context":Schedule("context",21600),"fred":Schedule("fred",21600),"eia":Schedule("eia",86400),"cftc":Schedule("cftc",86400),"universe":Schedule("universe",86400),"sec":Schedule("sec",86400),"regime":Schedule("regime",86400)}


def run_once(manager: UpdateManager | None=None) -> dict:
    manager=manager or UpdateManager()
    with ThreadPoolExecutor(max_workers=len(SCHEDULES)) as pool:
        jobs={name:pool.submit(getattr(manager,f"update_{name}")) for name in SCHEDULES}
        result={"checked_at":datetime.now(timezone.utc).isoformat()}
        for name,job in jobs.items():
            try: result[name]=job.result()
            except Exception as exc: result[name]={"status":"FAILED","error_type":type(exc).__name__}
        return result


def serve(manager: UpdateManager | None=None):
    manager=manager or UpdateManager();due={provider:0.0 for provider in SCHEDULES};pending={}
    with ThreadPoolExecutor(max_workers=len(SCHEDULES)) as pool:
        while True:
            now=time.monotonic()
            for provider,schedule in SCHEDULES.items():
                job=pending.get(provider)
                if job and job.done():
                    try: job.result()
                    except Exception: pass  # Module-safe provider health is recorded by each adapter.
                    pending.pop(provider);due[provider]=now+schedule.interval_seconds
                if provider not in pending and now>=due[provider]:
                    pending[provider]=pool.submit(getattr(manager,f"update_{provider}"))
            time.sleep(5)



if __name__=="__main__":
    parser=argparse.ArgumentParser(); parser.add_argument("--once",action="store_true"); args=parser.parse_args()
    print(run_once() if args.once else serve())
