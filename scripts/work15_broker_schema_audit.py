"""Read-only installed-SDK response schema audit; no session, secrets or network.

Checks precise discrepancies between Work15 broker parsing and Finance SDK 2.0.6
response blocks. Never instantiates LS, logs in, or transmits orders.
"""
import importlib
import inspect
from services.trading.bplus.work15.sdk_broker_runtime import blocks

def fields(model):
    cls=model if isinstance(model,type) else type(model)
    found=getattr(cls,'model_fields',None)
    if isinstance(found,dict):return sorted(found.keys())
    return []

def find_response(module_name):
    m=importlib.import_module(module_name)
    for name,obj in vars(m).items():
        if isinstance(obj,type) and ('OutBlock' in name or name.endswith('Response')):
            print('SCHEMA',module_name,name,','.join(fields(obj)))

def main():
    for tr in ('CIDBQ01500','CIDBQ03000','CIDBQ01800','CIDBQ02400'):
        module='programgarden_finance.ls.overseas_futureoption.accno.'+tr+'.blocks'
        try:find_response(module)
        except Exception as exc:print('SCHEMA_ERROR',tr,type(exc).__name__)
    for tr in ('o3105',):
        module='programgarden_finance.ls.overseas_futureoption.market.'+tr+'.blocks'
        try:find_response(module)
        except Exception as exc:print('SCHEMA_ERROR',tr,type(exc).__name__)
    import programgarden_finance.ls.overseas_futureoption.market.o3105.blocks as m
    obj=m.O3105InBlock(symbol='MNQZ26')
    print('QUOTE_REQUEST_FIELDS',','.join(fields(obj)))
    for tr,obj in blocks('MNQZ26','20261020').items():
        print('ACCOUNT_REQUEST_FIELDS',tr,','.join(fields(obj)))
    print('READ_ONLY_SCHEMA_AUDIT_COMPLETE; NETWORK=0; ORDERS=0')

if __name__=='__main__':main()
