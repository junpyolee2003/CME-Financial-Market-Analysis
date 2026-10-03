from __future__ import annotations

import pandas as pd
from .contracts import EventRecord


def validate_event(record: EventRecord) -> EventRecord:
    record.validate_pit()
    if record.directional_effect is not None: raise ValueError("political/event directional effect prohibited in Part 6A")
    if record.stage=="ELECTION_RESULT" and not record.result_known: raise ValueError("election result stage requires result_known")
    return record


def election_timing_features(observation_times: pd.Series,scheduled_at) -> pd.DataFrame:
    observation=pd.to_datetime(observation_times,utc=True);scheduled=pd.Timestamp(scheduled_at)
    scheduled=scheduled.tz_localize("UTC") if scheduled.tzinfo is None else scheduled.tz_convert("UTC")
    days=(scheduled-observation).dt.total_seconds()/86400
    return pd.DataFrame({"days_to_election":days,"election_event_within_5d":days.between(0,5),"election_event_within_10d":days.between(0,10),"election_event_within_20d":days.between(0,20)})
