"""Inspect installed SDK's real-time dispatch and subscription ACK offline.

No LS object construction, credentials, sockets, account TRs or orders.
Only prints source structure and code snippets, never live response contents.
"""
import inspect
from programgarden_finance.ls.overseas_futureoption.real import Real

def main():
    src=inspect.getsource(Real).splitlines()
    print('SDK_CLASS',Real.__module__+'.'+Real.__name__)
    targets=('_on_message_listeners','_tc123_connect','_add_real_order',
             '_connected_event','TC1','TC2','TC3','rsp_cd','tr_cd','rsp_msg',
             'recv(', 'json.loads','_ws.send','_on_message')
    hits=[]
    for i,line in enumerate(src):
        if any(k in line for k in targets):
            hits.append(i)
    selected=set()
    for i in hits:
        for j in range(max(0,i-5),min(len(src),i+7)):selected.add(j)
    print('SOURCE_LINES',len(src),'MATCHING',len(hits))
    last=-2
    for j in sorted(selected):
        if j>last+1:print('---')
        print(f'{j+1:04d} {src[j][:190]}')
        last=j
    print('OFFLINE_ONLY; NO_SESSION; NO_NETWORK; NO_ORDERS')
if __name__=='__main__':main()
