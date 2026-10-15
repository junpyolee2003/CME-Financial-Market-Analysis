"""Source-aware scheduler; cadence is intentionally no faster than source updates."""
from __future__ import annotations

import argparse
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime,timezone

from .update_manager import UpdateManager
from .automation_status import JOB_CONTRACTS, record_job_attempt, record_job_result


@dataclass(frozen=True)
class Schedule:
    provider: str
    interval_seconds: int

SCHEDULES={name:Schedule(name,int(contract["cadence_seconds"])) for name,contract in JOB_CONTRACTS.items()}


def run_once(manager: UpdateManager | None=None) -> dict:
    manager=manager or UpdateManager()
    attempts={name:datetime.now(timezone.utc).isoformat() for name in SCHEDULES}
    for name,attempted in attempts.items(): record_job_attempt(manager.store,name,attempted)
    with ThreadPoolExecutor(max_workers=len(SCHEDULES)) as pool:
        jobs={name:pool.submit(getattr(manager,f"update_{name}")) for name in SCHEDULES}
        result={"checked_at":datetime.now(timezone.utc).isoformat()}
        names={job:name for name,job in jobs.items()}
        for job in as_completed(names):
            name=names[job]
            try:
                result[name]=job.result();record_job_result(manager.store,name,attempts[name],result[name])
            except Exception as exc:
                result[name]={"status":"FAILED","error_type":type(exc).__name__};record_job_result(manager.store,name,attempts[name],error=exc)
        from services.axis1.operational import refresh
        from services.axis1.news import refresh as refresh_news
        result["axis1_derived"]=refresh(manager.store)
        result["news"]=refresh_news(manager.store)
        manager.store.write("health","SCHEDULER_HEARTBEAT",{"mode":"ONCE_COMPLETED","heartbeat_at":datetime.now(timezone.utc).isoformat()})
        return result


def serve(manager: UpdateManager | None=None):
    manager=manager or UpdateManager();due={provider:0.0 for provider in SCHEDULES};pending={};attempts={}
    news_due=0.0
    with ThreadPoolExecutor(max_workers=len(SCHEDULES)+1) as pool:
        while True:
            now=time.monotonic()
            manager.store.write("health","SCHEDULER_HEARTBEAT",{"mode":"SERVE","heartbeat_at":datetime.now(timezone.utc).isoformat()})
            if now>=news_due and ("news" not in pending or pending["news"].done()):
                from services.axis1.news import refresh as refresh_news
                pending["news"]=pool.submit(refresh_news,manager.store);news_due=now+300
            for provider,schedule in SCHEDULES.items():
                job=pending.get(provider)
                if job and job.done():
                    try:
                        record_job_result(manager.store,provider,attempts[provider],job.result())
                        from services.axis1.operational import refresh
                        refresh(manager.store)
                    except Exception as exc: record_job_result(manager.store,provider,attempts[provider],error=exc)
                    pending.pop(provider);due[provider]=now+schedule.interval_seconds
                if provider not in pending and now>=due[provider]:
                    attempts[provider]=datetime.now(timezone.utc).isoformat();record_job_attempt(manager.store,provider,attempts[provider])
                    pending[provider]=pool.submit(getattr(manager,f"update_{provider}"))
            time.sleep(5)



if __name__=="__main__":
    parser=argparse.ArgumentParser(); parser.add_argument("--once",action="store_true"); args=parser.parse_args()
    print(run_once() if args.once else serve())

