"""Source-aware scheduler; cadence is intentionally no faster than source updates."""
from __future__ import annotations

import argparse
import time
from dataclasses import dataclass
from datetime import datetime,timezone

from .update_manager import UpdateManager


@dataclass(frozen=True)
class Schedule:
    provider: str
    interval_seconds: int

SCHEDULES={"fred":Schedule("fred",21600),"eia":Schedule("eia",86400),"cftc":Schedule("cftc",86400),"sec":Schedule("sec",86400)}


def run_once(manager: UpdateManager | None=None) -> dict:
    manager=manager or UpdateManager()
    return {"checked_at":datetime.now(timezone.utc).isoformat(),"fred":manager.update_fred(),"eia":manager.update_eia(),"cftc":manager.update_cftc(),"sec":manager.update_sec()}


def serve(manager: UpdateManager | None=None):
    manager=manager or UpdateManager(); due={provider:0.0 for provider in SCHEDULES}
    while True:
        now=time.monotonic()
        for provider,schedule in SCHEDULES.items():
            if now>=due[provider]:
                getattr(manager,f"update_{provider}")(); due[provider]=now+schedule.interval_seconds
        time.sleep(30)


if __name__=="__main__":
    parser=argparse.ArgumentParser(); parser.add_argument("--once",action="store_true"); args=parser.parse_args()
    print(run_once() if args.once else serve())
