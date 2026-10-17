"""Versioned cross-track envelopes; existing inner B+/quant types stay authoritative.

RETROSPECTIVE is explicitly NOT historical receipt/PIT certification. A receipt
unknown in an archive stays null. No envelope confers broker/model approval.
"""
import json
import math
import re
from datetime import datetime, timezone
from ..validation import content_hash

VERSION = 'w1.contracts.v1'
ROLES = ('RETROSPECTIVE', 'SEALED_FORWARD', 'SYNTHETIC_QA')
KINDS = ('MarketEvent', 'FeatureSnapshot', 'ModelForecast', 'StrategyCandidate',
         'RiskDecision', 'ExecutionEvent', 'ForwardOutcome')
MNQ = re.compile(r'MNQ[HMUZ]\d{2}')
SHA = re.compile(r'[a-f0-9]{64}')


def timestamp(value):
    if not isinstance(value, str): raise ValueError('UTC_TIMESTAMP_REQUIRED')
    t = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if t.tzinfo is None or t.utcoffset().total_seconds() != 0:
        raise ValueError('EXPLICIT_UTC_REQUIRED')
    return t.astimezone(timezone.utc)


def finite_tree(value):
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError('FINITE_CONTRACT_VALUES_REQUIRED')
    if isinstance(value, dict):
        for v in value.values(): finite_tree(v)
    elif isinstance(value, (list, tuple)):
        for v in value: finite_tree(v)


def envelope(kind, payload, *, role, contract, decision_time_utc,
             source_id, source_hash, available_at_utc=None, received_at_utc=None,
             event_time_utc=None, identity=None):
    """Pure deterministic JSON envelope. No implicit wall clock or new approvals."""
    p = json.loads(json.dumps(payload, allow_nan=False))
    result = dict(schema_version=VERSION, kind=kind, role=role, contract=contract,
                  decision_time_utc=decision_time_utc, source_id=source_id,
                  source_hash=source_hash, available_at_utc=available_at_utc,
                  received_at_utc=received_at_utc, event_time_utc=event_time_utc,
                  identity=identity, payload=p, execution_permitted=False)
    result['envelope_hash'] = content_hash(result)
    validate_envelope(result)
    return result


def validate_envelope(value, *, kind=None, role=None):
    if value.get('schema_version') != VERSION or value.get('kind') not in KINDS:
        raise ValueError('W1_SCHEMA_OR_KIND')
    if kind and value['kind'] != kind: raise ValueError('W1_KIND_MISMATCH')
    if value.get('role') not in ROLES or (role and value['role'] != role):
        raise ValueError('W1_ROLE_ISOLATION')
    if value.get('execution_permitted') is not False: raise ValueError('W1_EXTERNAL_EXECUTION_LOCKED')
    if not MNQ.fullmatch(value.get('contract', '')): raise ValueError('W1_ACTUAL_MNQ_MONTH_REQUIRED')
    if not value.get('source_id') or not SHA.fullmatch(value.get('source_hash', '')):
        raise ValueError('W1_SOURCE_ID_HASH_REQUIRED')
    if content_hash({k:v for k,v in value.items() if k != 'envelope_hash'}) != value.get('envelope_hash'):
        raise ValueError('W1_ENVELOPE_HASH_MISMATCH')
    finite_tree(value)
    now = timestamp(value['decision_time_utc'])
    times = {k: timestamp(value[k]) for k in ('available_at_utc','received_at_utc','event_time_utc') if value.get(k) is not None}
    if any(t > now for t in times.values()): raise ValueError('W1_FUTURE_AVAILABILITY')
    if 'available_at_utc' in times and any(times[k] > times['available_at_utc'] for k in ('received_at_utc','event_time_utc') if k in times):
        raise ValueError('W1_AVAILABILITY_BEFORE_INPUT')
    if value['role'] == 'SEALED_FORWARD' and (value.get('received_at_utc') is None or value.get('available_at_utc') is None):
        raise ValueError('W1_MEASURED_FORWARD_RECEIPT_REQUIRED')
    p = value['payload']
    if not isinstance(p, dict): raise ValueError('W1_OBJECT_PAYLOAD_REQUIRED')
    if p.get('execution_permitted', False) is not False: raise ValueError('W1_PAYLOAD_EXECUTION_LOCKED')
    if value['kind'] in ('ModelForecast','StrategyCandidate') and value['role'] != 'SYNTHETIC_QA':
        if p.get('release_status') != 'RESEARCH' or p.get('research_approved', False):
            raise ValueError('W1_UNAPPROVED_RESEARCH_ONLY')
    if value['kind'] == 'FeatureSnapshot':
        if content_hash({k:v for k,v in p.items() if k != 'feature_vector_hash'}) != p.get('feature_vector_hash'):
            raise ValueError('W1_FEATURE_HASH_MISMATCH')
        if timestamp(p['decision_time_utc']) != now: raise ValueError('W1_FEATURE_DECISION_MISMATCH')
        for name, v in p.get('values', {}).items():
            if p.get('missing_mask', {}).get(name) != (v is None): raise ValueError('W1_MISSING_MASK_MISMATCH')
            if v is None: continue
            prov = p.get('provenance', {}).get(name)
            if not prov: raise ValueError('W1_FEATURE_PROVENANCE_REQUIRED')
            # Preserve the original archive hash: a later backfill collection receipt
            # is NOT a historical receipt, and cannot certify operational PIT.
            if value['role'] == 'RETROSPECTIVE' and prov.get('role') != 'RETROSPECTIVE_NOT_PIT_VERIFIED':
                raise ValueError('W1_RETROSPECTIVE_PROVENANCE_REQUIRED')
            archive = value['role'] == 'RETROSPECTIVE' and prov.get('role') == 'RETROSPECTIVE_NOT_PIT_VERIFIED'
            for key in ('available_at','published_at','received_at','observation_time'):
                if key == 'received_at' and archive: continue
                if prov.get(key) and timestamp(prov[key]) > now: raise ValueError('W1_FUTURE_FEATURE')
    if value['kind'] == 'ModelForecast':
        if p.get('horizon_minutes') not in (5,15,60): raise ValueError('W1_INDEPENDENT_HORIZON_REQUIRED')
        if not SHA.fullmatch(p.get('model_hash','')) or not SHA.fullmatch(p.get('feature_vector_hash','')):
            raise ValueError('W1_FORECAST_LINEAGE_REQUIRED')
        if timestamp(p['decision_time_utc']) != now: raise ValueError('W1_FORECAST_DECISION_MISMATCH')
    return value
