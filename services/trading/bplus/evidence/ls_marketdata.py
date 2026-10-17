"""One bounded LS quote-only probe: separate NQ/MNQ analysis contract roles.

No account TR, arbitrary endpoint, history recollection, retry or credentials in
receipts. A successful snapshot does not certify continuous data or live access.
"""
import re,hashlib
from datetime import datetime,timezone
import httpx
from services.trading.ls_auth_probe import TOKEN_URL
from services.trading.ls_mnq_probe import MASTER_URL


def probe(key,secret,symbol,*,client=None):
    if not re.fullmatch(r'(MNQ|NQ)[FGHJKMNQUVXZ]\d{2}',symbol):raise ValueError('EXACT_NQ_OR_MNQ_MARKETDATA_ONLY')
    receipt={'symbol':symbol,'role':'ANALYSIS_ONLY' if symbol.startswith('NQ') else 'MNQ_SINGLE_CONTRACT',
             'collected_at_utc':datetime.now(timezone.utc).isoformat(),'external_requests':0,
             'account_requests':0,'execution_permitted':False,'continuous_series_verified':False,
             'real_time_verified':False,'status':'BLOCKED_EXTERNAL','reason':'MISSING_DEMO_MARKETDATA_CREDENTIALS'}
    if not key or not secret:return receipt
    owned=client is None;c=client or httpx.Client(timeout=15,follow_redirects=False)
    try:
        receipt['external_requests']+=1
        auth=c.post(TOKEN_URL,data={'grant_type':'client_credentials','appkey':key,'appsecretkey':secret,'scope':'oob'})
        if auth.status_code!=200:return {**receipt,'reason':'OAUTH_HTTP_ERROR','http_status':auth.status_code}
        token=auth.json().get('access_token')
        if not isinstance(token,str) or not token:return {**receipt,'reason':'TOKEN_UNAVAILABLE'}
        receipt['external_requests']+=1
        r=c.post(MASTER_URL,headers={'authorization':'Bearer '+token,'content-type':'application/json; charset=UTF-8','tr_cd':'o3105','tr_cont':'N'},json={'o3105InBlock':{'symbol':symbol}})
        receipt.update(response_received_at_utc=datetime.now(timezone.utc).isoformat(),http_status=r.status_code,response_sha256=hashlib.sha256(r.content).hexdigest())
        if r.status_code!=200:return {**receipt,'reason':'MARKETDATA_HTTP_ERROR'}
        data=r.json();b=data.get('o3105OutBlock',{})
        if str(data.get('rsp_cd')) not in ('0','0000','00000') or b.get('Symbol')!=symbol:return {**receipt,'reason':'ENTITLEMENT_OR_EXACT_SYMBOL_UNVERIFIED'}
        price=float(b['TrdP'])
        if not 0<price<float('inf'):raise ValueError('INVALID_QUOTE')
        return {**receipt,'status':'SNAPSHOT_ONLY','reason':'QUOTE_NOT_CONTINUOUS_OR_REALTIME_ATTESTATION','price':price,
                'provider_date':b.get('OvsDate') if re.fullmatch(r'\d{8}',str(b.get('OvsDate',''))) else None,'provider_time':b.get('TrdTm') if re.fullmatch(r'\d{6}',str(b.get('TrdTm',''))) else None,'provider_clock_definition':'UNATTESTED'}
    except (httpx.HTTPError,ValueError,KeyError,TypeError):
        return {**receipt,'reason':'SANITIZED_MARKETDATA_FAILURE'}
    finally:
        if owned:c.close()
