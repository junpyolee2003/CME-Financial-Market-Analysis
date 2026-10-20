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
    real=sdk.overseas_futureoption().real()
    describe('REAL',real)
    for channel in ('TC1','TC2','TC3'):
        try:
            ch=getattr(real,channel)()
            describe(channel,ch)
            for name in sorted(n for n in dir(ch) if not n.startswith('_') and ('subscribe' in n.lower() or n.lower().startswith('on_'))):
                method=getattr(ch,name)
                try:
                    src=inspect.getsource(method)
                except (OSError,TypeError):continue
                # Only method source, never process environment, credentials or payloads.
                print('SOURCE',channel,name)
                print('\n'.join(src.splitlines()[:45]))
        except Exception as exc:
            print('CHANNEL_ERROR',channel,type(exc).__name__)
    print('INSPECTION_ONLY; CONNECTIONS=0; ORDERS=0')

if __name__=='__main__':main()
