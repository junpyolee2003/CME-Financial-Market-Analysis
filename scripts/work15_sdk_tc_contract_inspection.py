"""Inspect installed Finance SDK TC subscription API without opening a connection.

No credentials, account data, network or journal access. This inspects class
definitions only; do NOT use this to assert live subscription or broker flat.
"""
import inspect
import importlib
from programgarden_finance import LS

def describe(label, obj):
    print(label, 'CLASS', type(obj).__name__)
    for name in sorted(n for n in dir(obj) if not n.startswith('_') and any(w in n.lower() for w in ('tc1','tc2','tc3','subscribe','connect','message','register','on_'))):
        method=getattr(obj,name)
        try: sig=str(inspect.signature(method))
        except (TypeError,ValueError):sig='SIGNATURE_UNAVAILABLE'
        print('METHOD',name,sig)

def main():
    sdk=LS()
    # Authenticate SDK against a synthetic local provider before accessing
    # guarded API factories. This never accesses a real DEMO token.
    sdk.set_token_provider(provider=lambda **kw: ('TEST_ONLY_NOT_A_REAL_TOKEN',4102444800.0))
    if not sdk.login(appkey=None,appsecretkey=None,paper_trading=True):
        raise RuntimeError('SYNTHETIC_PROVIDER_LOGIN_FAILED')
    real=sdk.overseas_futureoption().real()
    describe('REAL',real)
    # TC channel factories may require an already connected WebSocket.
    # Inspect their definitions instead of invoking them on a fake session.
    for channel in ('TC1','TC2','TC3'):
        fn=getattr(type(real),channel,None)
        print('FACTORY',channel)
        try:print('\n'.join(inspect.getsource(fn).splitlines()[:65]))
        except (OSError,TypeError):print('SOURCE_UNAVAILABLE')
    # SDK package classes can be read without connecting or creating channels.
    import programgarden_finance.ls.overseas_futureoption.real as real_module
    for channel in ('TC1','TC2','TC3'):
        cls=getattr(real_module,'Real'+channel,None)
        if cls is None:
            print('CHANNEL_CLASS_NOT_EXPORTED',channel)
            continue
        print('CHANNEL_CLASS',channel)
        for name in sorted(n for n in dir(cls) if not n.startswith('_') and ('subscribe' in n.lower() or 'message' in n.lower() or 'request' in n.lower() or 'register' in n.lower())):
            fn=getattr(cls,name)
            try:signature=str(inspect.signature(fn))
            except (TypeError,ValueError):signature='UNKNOWN'
            print('CHANNEL_METHOD',channel,name,signature)
            try:print('\\n'.join(inspect.getsource(fn).splitlines()[:30]))
            except (OSError,TypeError):pass
    print('SDK_REAL_CLASS_MODULE',type(real).__module__)
    print('INSPECTION_ONLY; CONNECTIONS=0; ORDERS=0')

if __name__=='__main__':main()
