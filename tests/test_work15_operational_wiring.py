"""Behavior checks for source policy, real-fill state and single-claim ownership.
SDK input models come from installed finance 2.0.6 when SDK tests run. All
remote calls in these tests are local fakes, never broker transmissions.
"""
import asyncio,copy,hashlib,json,os,tempfile,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch,AsyncMock
from services.trading.bplus.work15.ovc_primary import dual_clock,observation,ObservationOutbox
from services.trading.bplus.work15.sdk_broker_runtime import page_evidence
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal
from services.trading.bplus.work15.fill_protection import FillProtection
from services.trading.bplus.work15.paper_release import sign,verify,PROJECT
from services.trading.bplus.work15.paper_execution import PaperExecution
from services.trading.bplus.work15.research_order_bridge import OrderCandidate
from services.trading.bplus.work15.ledger import Ledger

UTC=timezone.utc
END=datetime(2026,10,19,17,55,tzinfo=UTC)
MASTER=dict(Symbol='MNQZ26',ExchCd='CME',UntPrc=.25,LstngYr='2026',LstngM='12',FnlDlDt='20261218')
CAND=dict(status='UNCERTIFIED_CANDIDATE',contract='MNQZ26',start_at='2026-10-19T17:54:00+00:00',
    end_at=END.isoformat(),open=29740.,high=29750.,low=29735.,close=29748.5,volume=1939,
    sum_trdq=1939,totq_delta=1939,baseline_totq=10000,messages=100,dual_clock_checked_messages=100)

class SourceTests(unittest.TestCase):
    def test_dual_clocks_match_across_korea_date(self):
        frame=dict(header={'tr_cd':'OVC'},body=dict(symbol='MNQZ26',ovsdate='20261019',trdtm='125459',kordate='20261020',kortm='025459'))
        self.assertEqual(dual_clock(frame,'MNQZ26',END),END-timedelta(seconds=1))
        frame['body']['trdtm']='125458'
        with self.assertRaisesRegex(ValueError,'CLOCK_DISAGREEMENT'):dual_clock(frame,'MNQZ26',END)
    def test_single_source_admission_does_not_require_equal_chart(self):
        row=observation(CAND,MASTER,master_received_at=END+timedelta(seconds=5),now=END+timedelta(seconds=5))
        self.assertEqual(row['close'],29748.5)
        self.assertEqual(row['volume'],1939)
        self.assertTrue(row['provider_clock_verified'])
    def test_each_source_proof_is_required(self):
        for field,value in [('dual_clock_checked_messages',99),('totq_delta',1938),('baseline_totq',None)]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                observation(dict(CAND,**{field:value}),MASTER,master_received_at=END,now=END+timedelta(seconds=5))
        for field,value in [('ExchCd','OTHER'),('UntPrc',.5),('LstngM','09'),('FnlDlDt','20261020')]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                observation(CAND,dict(MASTER,**{field:value}),master_received_at=END,now=END+timedelta(seconds=5))
    def test_outbox_retry_preserves_first_actual_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            box=ObservationOutbox(Path(d)/'out.sqlite')
            first=observation(CAND,MASTER,master_received_at=END,now=END+timedelta(seconds=5))
            box.stage(first)
            later=dict(first,received_at=(END+timedelta(seconds=10)).isoformat())
            self.assertEqual(box.stage(later),first)
            with self.assertRaisesRegex(ValueError,'CONFLICT'):box.stage(dict(later,close=29749.))
            self.assertEqual(len(box.pending()),1);box.delivered(box.pending()[0][0]);box.close()
            box=ObservationOutbox(Path(d)/'out.sqlite');self.assertEqual(box.pending(),[]);box.close()
    def test_broker_no_data_and_missing_account_are_not_flat(self):
        account='private-test-account';fingerprint=hashlib.sha256(account.encode()).hexdigest()
        row=dict(status_code=200,rsp_cd='00000',error_msg='',header={'tr_cont':'N'},block1={'AcntNo':account},block2=[])
        self.assertEqual(page_evidence([row],expected_account_hash=fingerprint),([],[]))
        for change in ({'rsp_cd':'00707'},{'header':{'tr_cont':'Y'}},{'block1':{}},{'error_msg':'failed'}):
            self.assertTrue(page_evidence([dict(row,**change)],expected_account_hash=fingerprint)[1])
        self.assertTrue(page_evidence([row],expected_account_hash='')[1])

def plan(side='BUY'):
    return dict(contract='MNQZ26',side=side,quantity=1,stop_points=10.,target_points=20.,
        horizon_minutes=240,inference_id='i'*64,feature_hash='f'*64,model_release_id='legacy',model_release_hash='a'*64)

class FillTests(unittest.TestCase):
    def test_real_fill_then_three_way_reconciliation_and_pinned_levels(self):
        with tempfile.TemporaryDirectory() as d:
            j=BrokerCommandJournal(Path(d)/'j.sqlite');cmd='c'*64
            j.pin_entry_risk(cmd,plan());j.stage(cmd,'CIDBT00100',{'test':'entry'});j.mark_uncertain(cmd);j.record_reply(cmd,'broker-1')
            f=FillProtection(j,'MNQZ26')
            position=dict(IsuCodeVal='MNQZ26',BalQty=1,BnsTpCode='2',PchsPrc=100.,PosNo='position-1')
            order=dict(OrdDt='20261019',IsuCodeVal='MNQZ26',OvrsFutsOrdNo='broker-1',OrdQty=1,ExecQty=1,CancQty=0,RjtQty=0)
            remote=dict(OrdDt='20261019',IsuCodeVal='MNQZ26',OvrsFutsOrdNo='broker-1',ExecQty=1,AbrdFutsExecPrc=100.)
            self.assertEqual(f.reconcile([position],[order],[remote])['status'],'POSITION_FILL_PLAN_NOT_UNIQUELY_RECONCILED')
            body=dict(svc_id='CH01',ordr_no='broker-1',ccls_no='fill-1',ccls_dt='20261019',ordr_dt='20261019',
                      is_cd='MNQZ26',s_b_ccd='2',ccls_q='1',ccls_prc='100.00')
            self.assertTrue(f.capture_tc3(body));self.assertFalse(f.capture_tc3(body))
            self.assertEqual(f.reconcile([position],[order],[remote])['levels']['stop_price'],90.)
            self.assertEqual(f.trigger(89.75),'STOP');self.assertEqual(f.trigger(120.),'TARGET')
            j.close()
            j=BrokerCommandJournal(Path(d)/'j.sqlite');f=FillProtection(j,'MNQZ26')
            self.assertEqual(f.reconcile([position],[order],[remote])['levels']['target_price'],120.)
            with self.assertRaises(ValueError):f.capture_tc3(dict(body,svc_id='OTHER'))
            j.close()
    def test_known_internal_error_recovery_never_clears_another_fault(self):
        with tempfile.TemporaryDirectory() as d:
            ledger=Ledger(Path(d)/'work15_test.sqlite');ledger.trip('DIFFERENT_FAULT')
            with self.assertRaises(ValueError):ledger.recover_known_internal_error({'test':True})
            self.assertEqual(ledger.circuit()['reason'],'DIFFERENT_FAULT')
            ledger.trip('INTERNAL_SERVICE_ERROR');ledger.recover_known_internal_error({'test':True})
            self.assertIsNone(ledger.circuit());ledger.close()

class ConsentTests(unittest.TestCase):
    def test_expired_entry_consent_can_only_remain_pinned_for_protection(self):
        now=datetime.now(UTC);x=dict(scope='LS_DEMO_ONLY',project_id=PROJECT,contract='MNQZ26',
            max_quantity=1,entry_owner='PROGRAMGARDEN',account_sha256='b'*64,model_release_id='legacy',
            model_release_hash='a'*64,not_before=(now-timedelta(hours=2)).isoformat(),
            expires_at=(now-timedelta(hours=1)).isoformat(),allow_entries=True,allow_protection=True,max_entry_commands=1)
        document={'consent':x,'signature':sign(x,'k'*40)}
        with self.assertRaises(ValueError):verify(document,'k'*40)
        self.assertEqual(verify(document,'k'*40,require_current=False),x)
        altered=copy.deepcopy(document);altered['consent']['max_quantity']=2  # signed consent tampering is still rejected
        with self.assertRaises(ValueError):verify(altered,'k'*40,require_current=False)

class PaperOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.j=BrokerCommandJournal(self.root/'j.sqlite');self.f=FillProtection(self.j,'MNQZ26')
        self.f.reconcile([],[],[]);self.sent=[]
        outer=self
        class Request:
            def __init__(self,tr,body):self.tr=tr;self.body=body
            async def req_async(self):
                # UNKNOWN must be durable before a potentially transmitting await.
                outer.assertEqual(outer.j.state()['unknown_count'],1)
                outer.sent.append((self.tr,self.body.model_dump(mode='python')))
                return SimpleNamespace(status_code=200,rsp_cd='00000',block2=SimpleNamespace(OvrsFutsOrdNo='remote-'+str(len(outer.sent))))
        class Session:
            token_manager=SimpleNamespace(paper_trading=True)
            def overseas_futureoption(self):return self
            def order(self):return self
            def CIDBT00100(self,body):return Request('NEW',body)
            def CIDBT01000(self,body):return Request('CANCEL',body)
        self.r=SimpleNamespace(report={'status':'BROKER_EVIDENCE_VERIFIED'},execution_stream_evidence=lambda:{'ready':True},journal=self.j,session=Session(),contract='MNQZ26',expected='b'*64,
            snapshot={'verified':True,'trade_date':'20261019','quote':MASTER,'at':datetime.now(UTC).isoformat(),'rows':{
                'CIDBQ03000':[{'CrcyObjCode':'TOT(USD)','EvalAssetAmt':10000.}],
                'CIDBQ01500':[],'CIDBQ01800':[],'CIDBQ02400':[]}},
            tc_ack=True,last_poll=__import__('time').monotonic(),fill_manager=self.f,
            protection_task_running=True,entry_active=lambda:False)
        self.p=PaperExecution(self.r);self.p.prices_capacity=AsyncMock(return_value={'verified':True,'quantity':10,'price':100.})
        self.c=OrderCandidate('c'*64,'i'*64,'MNQZ26','BUY',1,10.,20.,240,'f'*64,'legacy','a'*64)
        now=datetime.now(UTC);x=dict(scope='LS_DEMO_ONLY',project_id=PROJECT,contract='MNQZ26',max_quantity=1,
            entry_owner='PROGRAMGARDEN',account_sha256='b'*64,model_release_id='legacy',model_release_hash='a'*64,
            not_before=(now-timedelta(seconds=5)).isoformat(),expires_at=(now+timedelta(hours=1)).isoformat(),
            allow_entries=True,allow_protection=True,max_entry_commands=1)
        path=self.root/'release.json';path.write_text(json.dumps({'consent':x,'signature':sign(x,'k'*40)}));path.chmod(0o600)
        self.env=patch.dict(os.environ,{'WORK15_PAPER_RELEASE_FILE':str(path),'WORK15_OPERATOR_SIGNING_KEY':'k'*40});self.env.start()
    def tearDown(self):self.env.stop();self.j.close();self.tmp.cleanup()
    def claim(self):return asyncio.run(self.p.claim(self.c,still_current=lambda:True))
    def test_claim_never_sends_entry_and_lost_reply_never_reclaims(self):
        result=self.claim()
        self.assertTrue(result['order_authorized']);self.assertEqual(self.sent,[])
        self.assertEqual(self.j.state()['unknown_count'],1)
        self.assertEqual(self.j.entry_risk(self.c.command_id)['stop_points'],10.)
        with self.assertRaisesRegex(ValueError,'UNKNOWN_COMMAND|ENTRY_BUDGET'):
            self.claim()
        self.assertEqual(self.sent,[])
    def test_claim_before_native_ack_stays_unknown_and_has_bounded_owned_grace(self):
        from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime
        self.claim()
        runtime=SDKBrokerRuntime(self.root);runtime.journal=self.j;runtime.paper=self.p
        self.assertTrue(runtime.awaiting_owned_claim_ack('20261019'))
        self.assertFalse(runtime.awaiting_owned_claim_ack('20261020'))
        self.j.db.execute('UPDATE work15_protection_consent SET claimed_at=claimed_at-31')
        self.assertFalse(runtime.awaiting_owned_claim_ack('20261019'))
        self.assertEqual(self.j.state()['unknown_count'],1)
        self.assertEqual(self.sent,[])
    def test_stop_during_claim_check_never_reserves(self):
        with self.assertRaisesRegex(ValueError,'CONTROL_OR_MODEL_CHANGED'):
            asyncio.run(self.p.claim(self.c,still_current=lambda:False))
        self.assertEqual(self.j.state()['unknown_count'],0)
        self.assertIsNone(self.j.db.execute('SELECT id FROM command').fetchone())
    def test_actual_fill_reduction_reverses_side_and_does_not_need_pg_lease(self):
        self.claim();self.j.record_reply(self.c.command_id,'entry-1')
        self.f.capture_tc3(dict(svc_id='CH01',ordr_no='entry-1',ccls_no='fill-1',ccls_dt='20261019',ordr_dt='20261019',
            is_cd='MNQZ26',s_b_ccd='2',ccls_q='1',ccls_prc='100.00'))
        positions=[dict(IsuCodeVal='MNQZ26',BalQty=1,BnsTpCode='2',PchsPrc=100.,PosNo='p1')]
        orders=[dict(OrdDt='20261019',IsuCodeVal='MNQZ26',OvrsFutsOrdNo='entry-1',OrdQty=1,ExecQty=1,CancQty=0,RjtQty=0)]
        fills=[dict(OrdDt='20261019',IsuCodeVal='MNQZ26',OvrsFutsOrdNo='entry-1',ExecQty=1,AbrdFutsExecPrc=100.)]
        self.r.snapshot['rows'].update(CIDBQ01500=positions,CIDBQ01800=orders,CIDBQ02400=fills)
        self.f.reconcile(positions,orders,fills);self.p.prices_capacity=AsyncMock(return_value=89.75)
        asyncio.run(self.p.supervise_once())
        self.assertEqual(len(self.sent),1);self.assertEqual(self.sent[0][0],'NEW')
        self.assertEqual(self.sent[0][1]['BnsTpCode'],'1');self.assertEqual(self.sent[0][1]['OrdQty'],1)
        self.assertEqual(self.p.status,'EXIT_ACK_AWAITING_REAL_FILL')
        with self.assertRaisesRegex(ValueError,'EXIT_ORDER_NOT_RECONCILED'):asyncio.run(self.p.supervise_once())
        self.assertEqual(len(self.sent),1)
    def test_stop_cancels_only_confirmed_unfilled_owned_entry(self):
        self.claim();self.j.record_reply(self.c.command_id,'entry-1')
        pending=[dict(OrdDt='20261019',IsuCodeVal='MNQZ26',OvrsFutsOrdNo='entry-1',OrdQty=1,ExecQty=0,CancQty=0,RjtQty=0)]
        self.r.snapshot['rows']['CIDBQ01800']=pending;self.f.reconcile([],pending,[])
        asyncio.run(self.p.supervise_once())
        self.assertEqual(self.sent[0][0],'CANCEL')
        self.assertEqual(self.sent[0][1]['OvrsFutsOrgOrdNo'],'entry-1')
        self.assertEqual(self.p.status,'CANCEL_ACK_AWAITING_BROKER_CONFIRMATION')

if __name__=='__main__':unittest.main()
