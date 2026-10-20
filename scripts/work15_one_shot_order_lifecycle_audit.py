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
    evidence=[]
    for index,row in enumerate(rows):
        if str(row.get('IsuCodeVal','')).strip()!=CONTRACT:continue
        q={k:int(row.get(k) or 0) for k in QTY}
        if any(v<0 for v in q.values()):
            print('INVALID_NEGATIVE_QUANTITY',index);continue
        # Print only short, non-identifying cross-row linkage evidence.
        fields=('OvrsFutsOrdNo','OvrsFutsOrgOrdNo','OvrsFutsOrdNo2',
                'OvrsFutsOrgOrdNo2','FcmOrdNo','ExecIsuNum')
        ids={k:hash_order(row.get(k,'')) for k in fields if str(row.get(k,'')).strip()}
        r=q['OrdQty']-q['ExecQty']-q['CancQty']-q['RjtQty']
        evidence.append((index,q,r,ids))
        print('ROW',index,'QTY',q,'REMAINING',r,'ID_HASHES',json.dumps(ids))
    print('LINKAGE_CANDIDATES')
    # Identify exact identifier equivalence across DIFFERENT REST fields;
    # a cancellation event cannot be treated as settlement without positive
    # linkage and corroborating quantities.
    for i,a,remaining,aid in evidence:
        if remaining<=0:continue
        for j,b,other_remaining,bid in evidence:
            if i==j or b['CancQty']<=0:continue
            pairs=[(ak,bk) for ak,av in aid.items() for bk,bv in bid.items()
                   if av==bv and av is not None]
            if pairs:
                print('POSSIBLE_CANCEL_LINK',i,j,'FIELDS',pairs,
                      'CANCEL_QTY',b['CancQty'],
                      'AUTO_NETTING_NOT_AUTHORIZED')
    print('NOTE: historical status remains uncertain until broker linkage is documented.')
    print('READ_ONLY_NO_ORDER_SENT')
if __name__=='__main__':
    try:asyncio.run(main())
    except Exception as exc:
        print('AUDIT_BLOCKED',type(exc).__name__)
        sys.exit(1)
