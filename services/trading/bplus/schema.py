"""v2 JSON schema is separate from the immutable one-contract v1 contract."""
import json
from pathlib import Path
from jsonschema import Draft202012Validator,FormatChecker
from ..data import utc
ROOT=Path(__file__).resolve().parents[3]

def validate(value):
    json.dumps(value,allow_nan=False)
    schema=json.loads((ROOT/'docs/competition2026/decision.bplus.v2.schema.json').read_text())
    Draft202012Validator(schema,format_checker=FormatChecker()).validate(value)
    if value['quantity']!=value['signal']['quantity'] or value['side']!=value['signal']['side']:raise ValueError('SIGNAL_HEADER_MISMATCH')
    if value['quantity']>value.get('sizing',{}).get('research_contract_cap',100):raise ValueError('CONFIGURED_CONTRACT_CAP_EXCEEDED')
    for layer in value.get('layers',{}).values():
        if layer.get('available_at_utc') and utc(layer['available_at_utc'])>utc(value['decision_at_utc']):raise ValueError('FUTURE_LAYER_IN_DECISION')
    return value


def migration_summary(v1):
    from ..portable import validate_decision
    validate_decision(v1)
    if v1['execution_permitted']:raise ValueError('ACTIVE_V1_DECISION_CANNOT_BE_AUTO_MIGRATED')
    return {'source_schema':'1.0.0','target_schema':'2.0.0','quantity_carried':v1['signal']['quantity'],
            'requires_new_independent_bplus_decision':True,'v1_one_contract_cap_preserved':True,'execution_permitted':False}
