"""Global UTC exposure accounting, independent of scope, labels or instrument aliases."""
from datetime import timedelta
import sqlite3
from ..contract import timestamp

# Published old 966-row final set, including its longest outcome; intentionally
# conservative across all instruments/scopes. Kept with code, not an optional DB.
EXPOSED = (('2026-10-08T16:15:00+00:00', '2026-10-14T21:00:00+00:00'),)
ARCHIVE_FRONTIER = '2026-10-15T05:05:00+00:00'

def interval(row):
    labels = list(row['labels'].values())
    return min(timestamp(x.get('label_start_utc',row['decision_time_utc'])) for x in labels), max(timestamp(x['label_end_utc']) for x in labels)

def overlaps(row, intervals=EXPOSED):
    a,b=interval(row)
    return any(a<=timestamp(y) and b>=timestamp(x) for x,y in intervals)

def assert_unexposed(rows):
    if any(overlaps(r) for r in rows):
        raise ValueError('EXPOSED_966_OR_OVERLAPPING_TARGET_INTERVAL')

def purged_before(rows, boundary, *, embargo_minutes=60, forbidden_events=()):
    """Time rather than row-count purge survives gaps/rolls and duplicate events."""
    cutoff=timestamp(boundary)-timedelta(minutes=max(60,embargo_minutes))
    forbidden=set(forbidden_events)
    return [r for r in rows if interval(r)[1]<cutoff and timestamp(r['decision_time_utc'])<cutoff
            and not forbidden.intersection(r.get('event_ids',()))]

def reserve_global(path,rows,plan_hash):
    assert_unexposed(rows)
    with sqlite3.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS global_exposure(start TEXT,end TEXT,plan TEXT)')
        existing=list(db.execute('SELECT start,end FROM global_exposure'))
        if any(overlaps(r,existing) for r in rows): raise ValueError('GLOBAL_TARGET_INTERVAL_ALREADY_RESERVED')
        db.executemany('INSERT INTO global_exposure VALUES(?,?,?)',[(a.isoformat(),b.isoformat(),plan_hash) for a,b in map(interval,rows)])


def assert_training_archive_only(rows):
    """Forward/outcome data cannot re-enter this frozen archival model fitter.

    Guard is date based as well as role based, so stripping/renaming a source
    label cannot bypass it. A future training-version review is separate work.
    """
    if any(r.get('dataset_role')=='SEALED_FORWARD' or interval(r)[1]>timestamp(ARCHIVE_FRONTIER) for r in rows):
        raise ValueError('FORWARD_OR_POST_ARCHIVE_DATA_FORBIDDEN_IN_TRAINING')
