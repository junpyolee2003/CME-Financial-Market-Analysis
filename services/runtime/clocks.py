"""Explicit data clocks. Observation dates are never publication timestamps."""
from datetime import date, datetime, timezone, timedelta
from math import isfinite


def utc(value):
    try:
        result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return result.astimezone(timezone.utc) if result.tzinfo else None
    except (ValueError, TypeError):
        return None


def available(row, now):
    """Reject explicit future/invalid clocks; date-only vintage means next UTC day.

    Unknown release times can support current descriptive context, never a claim
    of historical point-in-time availability. Caller must disclose that limit.
    """
    for key in ('available_at', 'released_at', 'release_timestamp'):
        if row.get(key) is not None:
            t = utc(row[key])
            if t is None or t > now:
                return False
    if row.get('vintage_is_release_day') and row.get('realtime_start'):
        try:
            d = date.fromisoformat(str(row['realtime_start'])[:10])
            if d + timedelta(days=1) > now.date():
                return False
        except ValueError:
            return False
    return True


def clocks(record):
    return {'observed_at': record.get('latest_observation_date') or record.get('latest_observation_period') or record.get('source_timestamp'),
            'released_at': record.get('released_at') or record.get('release_timestamp'),
            'available_at': record.get('available_at'),
            'collected_at': record.get('retrieved_at'),
            'last_successful_update': record.get('last_successful_update'),
            'release_time_status': record.get('release_time_status', 'UNKNOWN_NOT_OBSERVATION_DATE')}
