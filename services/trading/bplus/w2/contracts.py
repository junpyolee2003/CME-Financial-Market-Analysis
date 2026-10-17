"""Strict file/loopback protocol; never an external broker execution interface."""
import json
import re
from ..validation import content_hash
from ..w1.contracts import ROLES, MNQ, SHA

VERSION='w2.request.v1'
OPERATIONS=('STATUS','PROCESS','KILL','SNAPSHOT')
CLOUD_STATE='CLOUD_HOSTING_PENDING_COUPON'
_ID=re.compile(r'[A-Za-z0-9_.:-]{1,128}')
_CREDENTIAL_FIELDS={'api_key','apikey','api_secret','secret_key','access_token',
                   'refresh_token','password','private_key','authorization',
                   'telegram_session','account_number','account_id','broker_url'}


def _no_credentials(value):
    if isinstance(value,dict):
        for key,item in value.items():
            if str(key).lower() in _CREDENTIAL_FIELDS:
                raise ValueError('W2_CREDENTIALS_OR_ACCOUNT_FIELDS_FORBIDDEN')
            _no_credentials(item)
    elif isinstance(value,list):
        for item in value:_no_credentials(item)


def make_request(operation,payload,*,role,request_id,manifest_hash,contract='MNQZ26'):
    value=dict(version=VERSION,operation=operation,payload=json.loads(json.dumps(payload,allow_nan=False)),
        role=role,request_id=request_id,manifest_hash=manifest_hash,contract=contract,
        execution_permitted=False)
    value['request_hash']=content_hash(value)
    return validate_request(value)


def validate_request(value,*,expected_role=None,expected_manifest_hash=None):
    if set(value)!={'version','operation','payload','role','request_id','manifest_hash','contract','execution_permitted','request_hash'}:
        raise ValueError('W2_REQUEST_SCHEMA_FIELDS')
    if value['version']!=VERSION or value['operation'] not in OPERATIONS:
        raise ValueError('W2_REQUEST_VERSION_OR_OPERATION')
    if value['role'] not in ROLES or (expected_role is not None and value['role']!=expected_role):
        raise ValueError('W2_REQUEST_ROLE_ISOLATION')
    if not _ID.fullmatch(value.get('request_id','')):raise ValueError('W2_REQUEST_ID_REQUIRED')
    if not SHA.fullmatch(value.get('manifest_hash','')) or (expected_manifest_hash is not None and value['manifest_hash']!=expected_manifest_hash):
        raise ValueError('W2_PINNED_MANIFEST_MISMATCH')
    if not MNQ.fullmatch(value.get('contract','')):raise ValueError('W2_EXACT_MNQ_MONTH_ONLY')
    if value['execution_permitted'] is not False:raise ValueError('W2_EXECUTION_LOCKED')
    if not isinstance(value['payload'],dict):raise ValueError('W2_OBJECT_PAYLOAD_REQUIRED')
    _no_credentials(value['payload'])
    if content_hash({k:v for k,v in value.items() if k!='request_hash'})!=value['request_hash']:
        raise ValueError('W2_REQUEST_HASH_MISMATCH')
    return value


def response(request_id,payload):
    result=dict(version=VERSION,request_id=request_id,payload=payload,
                execution_permitted=False,cloud_state=CLOUD_STATE)
    return result|{'response_hash':content_hash(result)}
