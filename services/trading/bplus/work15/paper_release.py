"""Local, signed paper-only consent. No HTTP route can create or extend it.

Deployment never creates this file or signing key. A separate explicit user
approval must precede the operator's local signing step. Protection consent
is pinned per entry and survives entry STOP/expiry until reconciled flat.
"""
import hashlib,hmac,json,os,re,stat
from datetime import datetime,timezone
from pathlib import Path

PROJECT='944f856b-4884-40eb-be99-91d55790aa82'
FIELDS={'scope','project_id','contract','max_quantity','entry_owner','account_sha256',
        'model_release_id','model_release_hash','not_before','expires_at',
        'allow_entries','allow_protection','max_entry_commands'}

def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sign(value,key):return hmac.new(key.encode(),canonical(value),hashlib.sha256).hexdigest()
def verify(document,key,*,require_current=True):
    if len(key)<32 or not isinstance(document,dict) or set(document)!={'consent','signature'}:
        raise ValueError('PAPER_CONSENT_REQUIRED')
    x=document['consent']
    if not hmac.compare_digest(sign(x,key),str(document['signature'])):
        raise ValueError('PAPER_CONSENT_SIGNATURE_INVALID')
    if (set(x)!=FIELDS or x['scope']!='LS_DEMO_ONLY' or x['project_id']!=PROJECT
        or x['entry_owner'] not in ('PROGRAMGARDEN','WORK15_VM') or not (x['max_quantity']=='BROKER_MARGIN_MAX' or (type(x['max_quantity']) is int and x['max_quantity']>=1))
        or type(x['max_entry_commands']) is not int or not 1<=x['max_entry_commands']<=1000
        or not re.fullmatch(r'MNQ[HMUZ]\d{2}',str(x['contract']))
        or not re.fullmatch('[0-9a-f]{64}',str(x['account_sha256']))
        or not isinstance(x['model_release_id'],str) or not x['model_release_id']
        or not re.fullmatch('[0-9a-f]{64}',str(x['model_release_hash']))
        or type(x['allow_entries']) is not bool or x['allow_protection'] is not True):
        raise ValueError('PAPER_CONSENT_SCOPE_INVALID')
    a=datetime.fromisoformat(x['not_before']);b=datetime.fromisoformat(x['expires_at'])
    if a.tzinfo is None or b.tzinfo is None or not 0<(b-a).total_seconds()<=86400:
        raise ValueError('PAPER_CONSENT_TIME_INVALID')
    if require_current and not a<=datetime.now(timezone.utc)<b:
        raise ValueError('PAPER_CONSENT_NOT_CURRENT')
    return x

def load():
    path=os.environ.get('WORK15_PAPER_RELEASE_FILE','');key=os.environ.get('WORK15_OPERATOR_SIGNING_KEY','')
    if not path or not key:raise ValueError('USER_APPROVED_DEMO_OPERATING_RELEASE_REQUIRED')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd) as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_mode&0o077 or st.st_size>16384:
            raise ValueError('PAPER_CONSENT_PRIVATE_FILE_REQUIRED')
        document=json.load(f)
    return document,verify(document,key),key

