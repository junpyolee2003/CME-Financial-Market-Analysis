"""Multi-contract broker reconciliation; no live requests."""
import tempfile
from pathlib import Path
import pytest
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal
from services.trading.bplus.work15.fill_protection import FillProtection

def broker(qty=3,position_qty=3):
    return (
      [dict(IsuCodeVal='MNQZ26',BalQty=position_qty,BnsTpCode='2',
            PchsPrc=100.,PosNo='pos-1')],
      [dict(OrdDt='20261021',IsuCodeVal='MNQZ26',OvrsFutsOrdNo='broker-1',
            OrdQty=qty,ExecQty=qty,CancQty=0,RjtQty=0)],
      [dict(OrdDt='20261021',IsuCodeVal='MNQZ26',OvrsFutsOrdNo='broker-1',
            ExecQty=qty,AbrdFutsExecPrc=100.)])

def test_three_contracts_multiple_tc3_fills_reconcile_to_position():
    with tempfile.TemporaryDirectory() as tmp:
        journal=BrokerCommandJournal(Path(tmp)/'journal.sqlite')
        try:
            cmd='c'*64
            journal.pin_entry_risk(cmd,dict(
                contract='MNQZ26',side='BUY',quantity=3,
                stop_points=10.,target_points=20.,horizon_minutes=240,
                inference_id='i'*64,feature_hash='f'*64,
                model_release_id='legacy',model_release_hash='a'*64))
            journal.stage(cmd,'CIDBT00100',{'test':'entry'})
            journal.mark_uncertain(cmd)
            journal.record_reply(cmd,'broker-1')
            manager=FillProtection(journal,'MNQZ26')
            for n,q in enumerate((1,2),start=1):
                assert manager.capture_tc3(dict(svc_id='CH01',ordr_no='broker-1',
                    ccls_no=f'fill-{n}',ccls_dt='20261021',ordr_dt='20261021',
                    is_cd='MNQZ26',s_b_ccd='2',ccls_q=str(q),ccls_prc='100.00'))
            result=manager.reconcile(*broker())
            assert result['status']=='CONFIRMED_FILL_PROTECTION_LEVELS_READY'
            assert result['position_quantity']==3
            assert result['levels']['quantity']==3
            assert result['levels']['stop_price']==90.
            assert result['levels']['target_price']==120.
            assert manager.trigger(89.75)=='STOP'
            assert manager.reconcile(*broker(position_qty=2))['status']=='POSITION_FILL_PLAN_NOT_UNIQUELY_RECONCILED'
        finally:
            journal.close()
