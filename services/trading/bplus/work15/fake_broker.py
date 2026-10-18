"""Local synthetic execution only; no HTTP client, LS SDK or order transport."""
from .ledger import Ledger
from .features import utc
import math

class FakeBroker:
    def __init__(self,ledger):self.ledger=ledger
    def state(self):
        row=self.ledger.last('fake:');return row['state'] if row else dict(cash_usd=100000.,positions={},pending={},real_orders=0)
    def signal(self,event_id,signal,contract,at):
        key='fake:signal:'+event_id
        old=self.ledger.get(key)
        if old:return old['payload']
        s=self.state();side=signal['side']
        if side not in ['LONG','SHORT']:return dict(state=s,queued=False,execution_permitted=False)
        if contract in s['positions'] or contract in s['pending']:return dict(state=s,queued=False,reason='ONE_VIRTUAL_POSITION_PER_CONTRACT',execution_permitted=False)
        stop=math.ceil(signal['stop_points']*4)/4;target=math.floor(signal['target_points']*4)/4
        if stop<=0 or target<=0 or stop*2+4>1000 or s['cash_usd']<=90000:return dict(state=s,queued=False,reason='FAKE_RISK_BLOCK',execution_permitted=False)
        s['pending'][contract]=dict(side=1 if side=='LONG' else -1,at=at,stop_points=stop,target_points=target,horizon_minutes=signal['horizon_minutes'])
        payload=dict(state=s,queued=True,broker='FakeBroker',real_orders=0,execution_permitted=False);self.ledger.append(key,'FAKE_ONLY',payload);return payload
    def bar(self,event_id,b):
        key='fake:bar:'+event_id;old=self.ledger.get(key)
        if old:return old['payload']
        s=self.state();contract=b['contract'];fills=[];at=utc(b['start_at']);pos=s['positions'].get(contract);pending=s['pending'].get(contract)
        if pos is None and pending and at>utc(pending['at']):
            if (at-utc(pending['at'])).total_seconds()<=120:
                pos=dict(**pending,entry=float(b['open']),entry_at=at.isoformat());s['positions'][contract]=pos;s['cash_usd']-=2.;fills.append(dict(kind='FAKE_ENTRY',price=pos['entry'],quantity=1,fee_usd=2.))
            del s['pending'][contract]
        if pos:
            side=pos['side'];stop=pos['entry']-side*pos['stop_points'];target=pos['entry']+side*pos['target_points'];px=None;reason=None
            if pos.get('last_bar_at') and (at-utc(pos['last_bar_at'])).total_seconds()>60:px=float(b['open']);reason='CENSORED_DATA_GAP'
            elif (b['low']<=stop if side==1 else b['high']>=stop):px=min(stop,b['open']) if side==1 else max(stop,b['open']);reason='STOP'
            elif (b['high']>=target if side==1 else b['low']<=target):px=target;reason='TARGET'
            elif (at-utc(pos['entry_at'])).total_seconds()+60>=pos['horizon_minutes']*60:px=float(b['close']);reason='TIME'
            if px is not None:
                gross=side*(px-pos['entry']);penalty=max(0.,gross+pos['stop_points']) if reason=='CENSORED_DATA_GAP' else 0.;s['cash_usd']+=(gross-penalty)*2-2
                fills.append(dict(kind='FAKE_EXIT',price=px,quantity=1,net_usd=(gross-penalty)*2-4,reason=reason,fee_usd=2.,censor_penalty_usd=penalty*2));del s['positions'][contract]
            else:pos['last_bar_at']=at.isoformat()
        payload=dict(state=s,fills=fills,broker='FakeBroker',real_orders=0,execution_permitted=False)
        self.ledger.append(key,'FAKE_ONLY',payload);return payload
