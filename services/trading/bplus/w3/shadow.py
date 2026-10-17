"""Finite saved-model historical shadow; research observations are never live.

Cooperative time bounds apply BETWEEN saved-model events. There is no worker
installed after this CLI exits and no claim of an interruptible hard real-time
deadline inside a SQLite call. No account/transport/approval interface exists.
"""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import signal
import threading
import time

from .replay import run as replay
from .supervisor import atomic_status
from ..w2.storage import _sync_dir
import os
from ..w1.contracts import timestamp
from ..validation import content_hash

REQUIRED = ('macro', 'nq', 'news', 'events')

# Do not log arbitrary upstream JSON fields (e.g. headers, credentials,
# raw article bodies) in the model/strategy status output.
ALLOWED_INPUT_FIELDS = frozenset({
    'observed_at_utc', 'published_at_utc', 'received_at_utc',
    'available_at_utc', 'pit_verified', 'source_id', 'source_hash',
    'version', 'event_id', 'instrument_role',
})
PROVENANCE_FIELDS = ('source_id', 'source_hash', 'version', 'instrument_role')



def input_gate(inputs, decision_time_utc, *, max_age_seconds=300):
    """Strict future adapter contract. Missing is unknown, never neutral.

    Publication and first receipt remain distinct; restored_at cannot substitute
    for received_at. This function cannot approve a model or unlock G-INT3.
    """
    now = timestamp(decision_time_utc); blockers = []; provenance = {}
    if isinstance(inputs, dict) and any(component not in REQUIRED for component in inputs):
        blockers.append('UNKNOWN_INPUT_COMPONENT')
    if type(max_age_seconds) not in (int, float) or not math.isfinite(max_age_seconds) or max_age_seconds <= 0:
        raise ValueError('BETA_FINITE_FRESHNESS_LIMIT_REQUIRED')
    for name in REQUIRED:
        v = inputs.get(name) if isinstance(inputs, dict) else None
        if not isinstance(v, dict): blockers.append(name.upper() + '_UNAVAILABLE'); continue
        unknown = set(v) - ALLOWED_INPUT_FIELDS
        if unknown:
            blockers.append(name.upper() + '_UNKNOWN_INPUT_FIELDS')
            # Preserve only known, bounded identifiers, not actual raw records.
        provenance[name] = {key: v.get(key) for key in PROVENANCE_FIELDS
                            if isinstance(v.get(key), str) and len(v[key]) <= 128}
        try:
            observed, published, received, available = [timestamp(v[k]) for k in
                ('observed_at_utc','published_at_utc','received_at_utc','available_at_utc')]
            if not (observed <= available <= now and published <= available and received <= available):
                raise ValueError('FUTURE_OR_UNAVAILABLE')
            if (now-observed).total_seconds() > max_age_seconds:
                raise ValueError('STALE')
            if v.get('pit_verified') is not True or not v.get('source_id') or not v.get('version'):
                raise ValueError('PIT_SOURCE_VERSION')
            if not re.fullmatch(r'[a-f0-9]{64}', v.get('source_hash', '')):
                raise ValueError('SOURCE_HASH')
            if name == 'nq' and v.get('instrument_role') != 'VERIFIED_NQ_CONTINUOUS_ANALYSIS_ONLY':
                raise ValueError('NQ_NOT_VERIFIED')
            if name == 'news' and not v.get('event_id'):
                raise ValueError('NEWS_EVENT_ID')
        except (ValueError, TypeError, KeyError): blockers.append(name.upper() + '_INVALID_OR_STALE')
    blockers += ['MODEL_NOT_APPROVED','INDEPENDENT_OOS_MISSING','G_INT3_BLOCKED',
                 'CLOUD_HOSTING_PENDING_COUPON','NO_ACCOUNT_TRANSPORT']
    return dict(version='beta.input.gate.v2', decision_time_utc=decision_time_utc,
        input_provenance=provenance,
        input_components=[name for name in REQUIRED if isinstance(inputs, dict) and name in inputs],
        blockers=blockers, side='FLAT', quantity=0,
        strategy='NO_TRADE', execution_permitted=False)


class OperatorStop(RuntimeError): pass


def read_status(out):
    """Prefer a hash-checked immutable terminal receipt over a cached heartbeat."""
    out=Path(out);terminal=out/'terminal_receipt.json'
    if terminal.exists():
        result=json.loads(terminal.read_text())
        if result.get('receipt_hash') != content_hash({k:v for k,v in result.items() if k!='receipt_hash'}):
            raise ValueError('BETA_TERMINAL_RECEIPT_HASH_MISMATCH')
        if result.get('execution_permitted') is not False or result.get('G_INT3')!='BLOCKED':
            raise ValueError('BETA_STATUS_EXECUTION_LOCK_REQUIRED')
        return result
    result=json.loads((out/'status.json').read_text())
    if result.get('state')=='ACTIVE':
        observed=timestamp(result['observed_at_utc'])
        age=(datetime.now(timezone.utc)-observed).total_seconds()
        if not 0<=age<=10:
            return dict(version='beta.shadow.health.v1',state='BLOCKED_STALE_OBSERVABILITY',
                        execution_permitted=False,G_INT3='BLOCKED')
    return result


def run(study, archive, out, *, seconds=600, max_events=20, stop_path=None):
    if type(max_events) is not int or not 1 <= max_events <= 2325 or not 0 < seconds <= 3600:
        raise ValueError('BETA_FINITE_LIMITS_REQUIRED')
    out = Path(out)
    if out.exists(): raise ValueError('BETA_NEW_OUTPUT_REQUIRED')
    out.mkdir(parents=True, mode=0o700)
    status_path = out / 'status.json'; started = time.monotonic(); stopped = threading.Event()
    previous = {}; count = 0; decisions = []
    def request_stop(*_): stopped.set()
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGTERM, signal.SIGINT): previous[sig] = signal.signal(sig, request_stop)
    def progress(value):
        nonlocal count
        if value['phase'] == 'BEFORE_EVENT':
            if stopped.is_set() or (stop_path and Path(stop_path).exists()): raise OperatorStop('OPERATOR_STOP')
            if time.monotonic() - started >= seconds: raise OperatorStop('FINITE_DEADLINE')
            return
        count = value['completed']; d = value['decision']
        if d['side'] != 'FLAT' or d['quantity'] or d.get('fake_order_status'):
            raise AssertionError('BETA_RESEARCH_INTENT_FORBIDDEN')
        gate = input_gate({}, value['decision_time_utc'])
        decisions.append({'decision_id':d['decision_id'],'forecast_set_hash':value['forecast_set_hash'],
                          'candidate_hash':value['candidate_hash'],'blockers':d['blockers']})
        atomic_status(status_path, dict(version='beta.shadow.status.v1',state='ACTIVE',
            completed=count, gate=gate, core_lineage_hash=content_hash(decisions),
            observed_at_utc=datetime.now(timezone.utc).isoformat(),
            observed_at_scope='CURRENT_PROCESS_RECEIPT_NOT_HISTORICAL_MARKET_RECEIPT',
            execution_permitted=False))
    common = dict(version='beta.shadow.receipt.v1', scope='EXPOSED_RETROSPECTIVE_NOT_FORWARD',
        max_events=max_events, seconds_limit=seconds, timeout_scope='COOPERATIVE_BETWEEN_EVENTS',
        actual_news_records=0, real_forward_observations=0, approved_models=0,
        approved_strategies=0, external_orders=0, external_account_requests=0,
        G_INT3='BLOCKED', execution_permitted=False, automatic_retry=False)
    try:
        result = replay(study, archive, out/'replay', limit=max_events, on_progress=progress)
        receipt = dict(common, state='STOPPED', completed=count, replay_report_hash=result['report_hash'],
            gate=input_gate({}, result['replay']['source'].get('last_observation_utc') or
                            datetime.now(timezone.utc).isoformat()),
            core_lineage_hash=content_hash(decisions), integrity=result['restore_integrity'])
    except OperatorStop as exc:
        receipt = dict(common, state='STOPPED_BY_OPERATOR_OR_DEADLINE', reason=str(exc), completed=count)
    except BaseException as exc:
        atomic_status(status_path, dict(common, state='BLOCKED_REVIEW_REQUIRED', completed=count,
            error_type=type(exc).__name__, automatic_repair=False))
        raise
    finally:
        for sig, handler in previous.items(): signal.signal(sig, handler)
    receipt['receipt_hash'] = content_hash(receipt)
    # A terminal proof is written once, separately from the replaceable heartbeat.
    # Observers never infer continued execution from an old ACTIVE heartbeat.
    with (out/'terminal_receipt.json').open('x') as stream:
        os.chmod(stream.name,0o600)
        json.dump(receipt,stream,sort_keys=True,indent=2);stream.write('\n')
        stream.flush();os.fsync(stream.fileno())
    _sync_dir(out);atomic_status(status_path, receipt)
    if read_status(out)!=receipt:raise ValueError('BETA_TERMINAL_WRITE_READBACK_FAILED')
    return receipt


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('study','archive','out'): p.add_argument('--'+name)
    p.add_argument('--inspect',help='Read-only terminal proof / heartbeat health; starts no worker')
    p.add_argument('--seconds', type=float, default=600); p.add_argument('--max-events', type=int, default=20)
    p.add_argument('--stop-path'); a = p.parse_args()
    if a.inspect:
        print(json.dumps(read_status(a.inspect),sort_keys=True,indent=2));return
    if not all((a.study,a.archive,a.out)):p.error('--study --archive --out are required for a finite replay')
    print(json.dumps(run(a.study,a.archive,a.out,seconds=a.seconds,max_events=a.max_events,
                         stop_path=a.stop_path), sort_keys=True, indent=2))


if __name__ == '__main__': main()
