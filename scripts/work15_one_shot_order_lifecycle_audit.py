"""Read-only same-account LS DEMO order lifecycle audit; no order transport.

Runs one CIDBQ01800 lookup using the existing shared token. Reveals no
account number, token, raw order number or unapproved free-text fields.
"""
import asyncio,collections,hashlib,os,pathlib,subprocess,sys,json
from programgarden_finance import LS
from services.trading.bplus.work15.shared_demo_token import consume
from services.trading.bplus.work15.sdk_broker_runtime import blocks,page_evidence,asdict

ROOT=pathlib.Path(__file__).resolve().parents[1]
CONTRACT='MNQZ26'
# Narrow, known account order fields plus potential linkage fields.
QTY=('OrdQty','ExecQty','CancQty','RjtQty')
REVIEW=('OrdStatCode','OrdPtnCode','BnsTpCode','QryTpCode',
        'OrdCndiCode','OrdTpCode','OrdStatus','OrdStat',
        'OrgOrdNo','OrgnOrdNo','OvrsFutsOrgOrdNo','OvrsFutsOrgnOrdNo',
        'OvrsFutsOrdNo','OrdDt','IsuCodeVal')
def hash_order(v):
    return hashlib.sha256(str(v).strip().encode()).hexdigest()[:12] if str(v).strip() else None

async def main():
    pid=subprocess.check_output(['systemctl','show','work15-ai','-p','MainPID','--value'],text=True).strip()
    if not pid.isdigit() or int(pid)==0:raise RuntimeError('AI_SERVICE_NOT_RUNNING')
    environ=dict(x.decode().split('=',1) for x in pathlib.Path('/proc/'+pid+'/environ').read_bytes().split(b'\0') if b'=' in x)
    expected=environ.get('WORK15_EXPECTED_ACCOUNT_SHA256','')
    path=pathlib.Path(environ['WORK15_SHARED_DEMO_TOKEN_FILE'])
    session=LS()
    session.set_token_provider(provider=lambda **kwargs:consume(path))
    if await session.async_login(appkey=None,appsecretkey=None,paper_trading=True) is not True:
        raise RuntimeError('DEMO_SESSION_UNAVAILABLE')
    # The same date as the actual MNQ order / cancel / fill case.
    date='20261020'
    body=blocks(CONTRACT,date)['CIDBQ01800']
    responses=await session.overseas_futureoption().accno().CIDBQ01800(body=body).occurs_req_async(delay=1,max_pages=10)
    rows,issues=page_evidence(responses,expected_account_hash=expected,tr='CIDBQ01800')
    if issues:
        print('BROKER_ORDER_EVIDENCE_UNVERIFIED',issues);return
    print('REST_ORDER_ROWS',len(rows))
    for index,row in enumerate(rows):
        if str(row.get('IsuCodeVal','')).strip()!=CONTRACT:continue
        quantities={}
        for k in QTY:
            try:quantities[k]=int(row[k])
            except (KeyError,TypeError,ValueError):quantities[k]='MISSING_OR_INVALID'
        identifiers={k:hash_order(row.get(k,'')) for k in REVIEW if 'OrdNo' in k and k in row}
        flags={k:str(row[k])[:30] for k in REVIEW if k in row and 'OrdNo' not in k}
        remaining=(quantities['OrdQty']-quantities['ExecQty']-
                   quantities['CancQty']-quantities['RjtQty']
                   if all(type(v)==int for v in quantities.values()) else None)
        # Discover keys only; raw values may contain account/order/private data.
        potential_names=[k for k in row if any(w in k.lower() for w in ('org','ord','canc','exec','stat','rjt','cont'))]
        # Compare only hashed relationship candidates, never raw private IDs.
        # Suffix-2 / exchange-reference fields are not interchangeable with
        # OvrsFutsOrgOrdNo without inspecting their values across records.
        relationship_fields={k:hash_order(row[k]) for k in potential_names
                             if any(w in k.lower() for w in ('ordno','ordnum','orgord','orgnord','excisunum','fcmordno'))
                             and row.get(k) not in (None,'')}
        print('ROW',index,json.dumps(dict(quantity=quantities,remaining=remaining,
              ids_hashed=identifiers,relationship_id_hashes=relationship_fields,flags=flags,possible_lifecycle_fields=sorted(potential_names)),ensure_ascii=False))
    print('READ_ONLY_NO_ORDER_SENT')
if __name__=='__main__':
    try:asyncio.run(main())
    except Exception as exc:
        print('AUDIT_BLOCKED',type(exc).__name__)
        sys.exit(1)
