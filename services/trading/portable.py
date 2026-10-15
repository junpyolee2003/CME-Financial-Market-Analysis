"""Versioned decision export and strict shape/time/finite-value checks."""
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import ceil, floor, isfinite
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
from .core import Signal
from .data import utc
ROOT=Path(__file__).resolve().parents[2]

def validate_decision(value):
    if value.get('schema_version')=='2.0.0':
        from .bplus.schema import validate
        return validate(value)
    # JSON Schema's number type accepts NaN in Python; reject it explicitly.
    json.dumps(value,allow_nan=False)
    schema=json.loads((ROOT/'docs/competition2026/decision.schema.json').read_text())
    Draft202012Validator(schema,format_checker=FormatChecker()).validate(value)
    t=utc(value['decision_at_utc'])
    for field in ('quote_at_utc','last_completed_bar_at_utc'):
        stamp=value['market_data'].get(field)
        if stamp and utc(stamp)>t:
            raise ValueError('FUTURE_DATA_IN_DECISION')
    signal=value['signal']
    if signal['side']!='FLAT' and signal.get('entry_reference_price') is not None:
        price=signal['entry_reference_price']
        stop,target=signal['stop_price'],signal['target_price']
        if stop is None or target is None or not (stop<price<target if signal['side']=='LONG' else target<price<stop):
            raise ValueError('INVALID_PROTECTIVE_PRICE_DIRECTION')
    return value

def export_candidate(signal: Signal, contract, price, dataset_role, provider, repo_commit, data_revision):
    record=json.loads((ROOT/'docs/competition2026/decision.example.NO_TRADE.json').read_text())
    stamp=(signal.as_of or datetime.now(timezone.utc)).isoformat()
    record.update(decision_at_utc=stamp,contract=contract,mode='PAPER')
    record['decision_id']='candidate-'+sha256(f'{contract}|{stamp}|{data_revision}'.encode()).hexdigest()[:32]
    role=dataset_role if dataset_role!='SYNTHETIC_TEST_ONLY' else 'UNVERIFIED'
    record['market_data'].update(source_role=role,provider=provider,last_completed_bar_at_utc=stamp,
                                  completed_bar=True,actual_contract=role.startswith('ACTUAL_CME_CONTRACT'),price=price)
    direction=1 if signal.side=='LONG' else -1
    stop=target=None
    if signal.side!='FLAT':
        stop=price-direction*ceil(signal.stop_distance_points/0.25)*0.25
        target=price+direction*floor(signal.target_distance_points/0.25)*0.25
    record['signal'].update(side=signal.side,quantity=0 if signal.side=='FLAT' else 1,reason_code=signal.reason,
                             entry_reference_price=price,stop_price=stop,target_price=target)
    record['risk']['blockers']=['DEVELOPMENT_FAKE_BROKER_ONLY','NO_APPROVED_RELEASE']
    record['provenance'].update(repo_commit=repo_commit,data_revision=data_revision)
    record['execution_permitted']=False
    return validate_decision(record)
