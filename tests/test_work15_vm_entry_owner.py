"""VM-owner integration with an in-memory fake SDK; never contacts LS."""
import asyncio
from dataclasses import asdict
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace
import os,tempfile,unittest
from unittest.mock import AsyncMock,patch
from services.trading.bplus.work15.paper_execution import PaperExecution
from services.trading.bplus.work15.research_order_bridge import OrderCandidate
from services.trading.bplus.work15.ls_live_admission import LiveAdmission,FLAGS
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal,JournalBlocked

KEY='fake-signing-key-used-only-in-unit-tests-0123456789'
class Block:
    OrdDt='20261022'
    def model_dump(self,mode='python'):
        return dict(OrdDt=self.OrdDt,IsuCodeVal='MNQZ26',FutsOrdTpCode='1',
            BnsTpCode='2',AbrdFutsOrdPtnCode='2',OvrsDrvtOrdPrc=21000.25,CndiOrdPrc=0.,OrdQty=3)

class VMEntryOwner(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'commands.sqlite'
        self.j=BrokerCommandJournal(self.path);self.calls=0;self.failure=False
        outer=self
        class Request:
            async def req_async(self):
                outer.calls+=1
                if outer.failure:raise TimeoutError('fake SDK timeout')
                return SimpleNamespace(status_code=200,rsp_cd='00000',
                    block2=SimpleNamespace(OvrsFutsOrdNo='test-broker-42'))
        session=SimpleNamespace(token_manager=SimpleNamespace(paper_trading=True),
            overseas_futureoption=lambda:SimpleNamespace(order=lambda:SimpleNamespace(
                CIDBT00100=lambda body:Request())))
        runtime=SimpleNamespace(journal=self.j,session=session,contract='MNQZ26',fill_manager=SimpleNamespace())
        self.paper=PaperExecution(runtime)
        self.c=OrderCandidate('e'*64,'test-inference-long-enough','MNQZ26','BUY',3,
            15.,30.,15,'f'*64,'four-family-majority-v1','a'*64,21000.25)
        self.admission=LiveAdmission(scope='LS_PAPER_ONLY',expected_contract='MNQZ26',
            expected_trade_date='20261022',initial_equity_usd=100000.,current_equity_usd=100000.,
            approved_until_utc=(datetime.now(timezone.utc)+timedelta(seconds=40)).isoformat(),
            max_order_quantity=3,**{f:True for f in FLAGS})
        self.paper.prepare=AsyncMock(return_value=({'test':'pinned'},KEY,Block(),self.admission))
        self.env=patch.dict(os.environ,{'WORK15_ENTRY_EXECUTION_OWNER':'WORK15_VM',
            'WORK15_VM_ENTRY_DISPATCH_ENABLED':'1','WORK15_ENTRY_DEPLOY_LOCK':'0'})
        self.env.start()
    async def asyncTearDown(self):
        self.env.stop();self.j.close();self.tmp.cleanup()
    async def test_ack_is_not_fill_and_risk_is_pinned(self):
        out=await self.paper.execute_entry(self.c,still_current=lambda:True)
        self.assertEqual(self.calls,1);self.assertEqual(out['command_state'],'ACK_NOT_FILL')
        self.assertIsNone(out['fill_confirmed']);self.assertFalse(out['execution_permitted'])
        self.assertEqual(self.j.entry_risk(self.c.command_id)['quantity'],3)
        self.assertEqual(self.j.db.execute('SELECT equity_usd FROM work15_entry_equity_baseline').fetchone(),('100000.0',))
        with self.assertRaisesRegex(ValueError,'POST_DISPATCH_BROKER_RECONCILIATION_REQUIRED'):
            self.paper.require_post_dispatch_snapshot({'collection_started_at':'2026-01-01T00:00:00+00:00'})
        self.paper.require_post_dispatch_snapshot({'collection_started_at':
            (datetime.now(timezone.utc)+timedelta(seconds=1)).isoformat()})
    async def test_concurrent_duplicate_has_one_sdk_call(self):
        out=await asyncio.gather(*(self.paper.execute_entry(self.c,still_current=lambda:True) for _ in range(2)))
        self.assertEqual(self.calls,1)
        self.assertEqual(sum(x.get('transport_attempted') is True for x in out),1)
    async def test_timeout_blocks_retry(self):
        self.failure=True
        first=await self.paper.execute_entry(self.c,still_current=lambda:True)
        again=await self.paper.execute_entry(self.c,still_current=lambda:True)
        self.assertEqual(first['command_state'],'UNKNOWN_RECONCILE_REQUIRED')
        self.assertFalse(again['transport_attempted']);self.assertEqual(self.calls,1)
    async def test_restart_does_not_resend_uncertain_entry(self):
        self.failure=True;await self.paper.execute_entry(self.c,still_current=lambda:True)
        self.j.close();self.j=BrokerCommandJournal(self.path)
        self.paper.j=self.j;self.paper.db=self.j.db;self.paper.adapter.journal=self.j
        out=await self.paper.execute_entry(self.c,still_current=lambda:True)
        self.assertFalse(out['transport_attempted']);self.assertEqual(self.calls,1)
        self.assertTrue(self.j.state()['kill'])
    async def test_release_failure_never_reserves_or_sends(self):
        self.paper.prepare.side_effect=ValueError('SIGNED_ENTRY_OWNER_MISMATCH')
        with self.assertRaisesRegex(ValueError,'SIGNED_ENTRY_OWNER_MISMATCH'):
            await self.paper.execute_entry(self.c,still_current=lambda:True)
        self.assertEqual(self.calls,0);self.assertIsNone(self.j.command_status(self.c.command_id))
    async def test_unsigned_extra_quantity_rejected(self):
        self.paper.prepare.return_value=({'test':'pinned'},KEY,Block(),
            LiveAdmission(**{**asdict(self.admission),'max_order_quantity':2}))
        with self.assertRaises(PermissionError):
            await self.paper.execute_entry(self.c,still_current=lambda:True)
        self.assertEqual(self.calls,0)
    async def test_owner_mismatch_blocks_entry(self):
        os.environ['WORK15_ENTRY_EXECUTION_OWNER']='PROGRAMGARDEN'
        with self.assertRaisesRegex(ValueError,'VM_ENTRY_OWNER_NOT_CONFIGURED'):
            await self.paper.execute_entry(self.c,still_current=lambda:True)
        self.assertEqual(self.calls,0)
    async def test_legacy_pg_claim_disabled_in_vm_mode(self):
        with self.assertRaisesRegex(ValueError,'PROGRAMGARDEN_ENTRY_OWNER_DISABLED'):
            await self.paper.claim(self.c,still_current=lambda:True)
        self.assertEqual(self.calls,0)
    async def test_stop_after_reservation_never_dispatches_or_retries(self):
        flags=iter([True,False])
        with self.assertRaisesRegex(ValueError,'VM_ENTRY_CHANGED_AFTER_RESERVATION'):
            await self.paper.execute_entry(self.c,still_current=lambda:next(flags))
        self.assertEqual(self.j.command_status(self.c.command_id)['command_state'],'VM_RESERVED_NOT_SENT')
        self.assertEqual(self.j.state()['unknown_count'],1)
        out=await self.paper.execute_entry(self.c,still_current=lambda:True)
        self.assertFalse(out['transport_attempted']);self.assertEqual(self.calls,0)
    async def test_reservation_rolls_back_all_pins_on_storage_failure(self):
        self.j.db.execute("CREATE TRIGGER refuse_baseline BEFORE INSERT ON work15_entry_equity_baseline BEGIN SELECT RAISE(ABORT,'test disk failure'); END")
        with self.assertRaises(Exception):
            await self.paper.execute_entry(self.c,still_current=lambda:True)
        for table in ('command','entry_risk','work15_protection_consent','work15_command_scope','work15_entry_equity_baseline'):
            self.assertEqual(self.j.db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0],0)
        self.assertEqual(self.calls,0)
    async def test_exact_reservation_payload_and_one_consumption(self):
        plan={k:getattr(self.c,k) for k in ('contract','side','quantity','stop_points','target_points',
            'horizon_minutes','inference_id','feature_hash','model_release_id','model_release_hash')}
        self.j.reserve_vm_entry(self.c.command_id,Block().model_dump(),plan,{},Block.OrdDt,100000.)
        changed=Block().model_dump();changed['OrdQty']=4
        with self.assertRaises(JournalBlocked):self.j.consume_vm_reservation(self.c.command_id,changed)
        self.j.consume_vm_reservation(self.c.command_id,Block().model_dump())
        with self.assertRaises(JournalBlocked):self.j.consume_vm_reservation(self.c.command_id,Block().model_dump())
        self.assertEqual(self.j.command_status(self.c.command_id)['transport_attempts'],1)
    async def test_partial_fill_reducer_survives_entry_lock_and_failed_exit_never_repeats(self):
        await self.paper.execute_entry(self.c,still_current=lambda:True)
        self.paper.consent_for=lambda entry:{}
        self.paper.protection_snapshot=lambda:{}
        self.paper.r.fill_manager.status=lambda:{'status':'CONFIRMED_FILL_PROTECTION_LEVELS_READY',
            'position_quantity':2,'position_side':'BUY','levels':{'command_id':self.c.command_id}}
        class Exit(Block):
            def model_dump(self,mode='python'):
                value=super().model_dump(mode);value.update(OrdQty=2,BnsTpCode='1');return value
        os.environ['WORK15_ENTRY_DEPLOY_LOCK']='1'
        os.environ['WORK15_VM_ENTRY_DISPATCH_ENABLED']='0'
        self.failure=True
        await self.paper.transmit_reduction(self.c.command_id,'NEW','d'*64,Exit())
        self.assertEqual(self.calls,2)
        self.assertEqual(self.j.command_status('d'*64)['command_state'],'UNKNOWN_RECONCILE_REQUIRED')
        await self.paper.transmit_reduction(self.c.command_id,'NEW','d'*64,Exit())
        self.assertEqual(self.calls,2)
    async def test_exit_cannot_exceed_confirmed_partial_position(self):
        self.paper.consent_for=lambda entry:{}
        self.paper.protection_snapshot=lambda:{}
        self.paper.r.fill_manager.status=lambda:{'status':'CONFIRMED_FILL_PROTECTION_LEVELS_READY',
            'position_quantity':2,'position_side':'SELL','levels':{'command_id':self.c.command_id}}
        with self.assertRaisesRegex(ValueError,'EXIT_MUST_ONLY_REDUCE_CONFIRMED_POSITION'):
            await self.paper.transmit_reduction(self.c.command_id,'NEW','d'*64,Block())
        self.assertEqual(self.calls,0)

class VMHTTPGates(unittest.TestCase):
    def test_status_uses_the_live_broker_journal_owner_event_loop(self):
        from contextlib import asynccontextmanager
        from fastapi.testclient import TestClient
        from tests.test_work15_signal_service_regression import service_module,assets
        with tempfile.TemporaryDirectory() as root:
            module=service_module();app=module.create_app(assets(root,'models'),Path(root)/'work15_research.sqlite','t'*40)
            @asynccontextmanager
            async def local_lifespan(app):
                journal=BrokerCommandJournal(Path(root)/'broker.sqlite')
                journal.stage('a'*64,'CIDBT00100',{})
                app.state.broker_runtime=SimpleNamespace(journal=journal,fill_manager=None,
                    snapshot=None,status=lambda:{'status':'TEST_READ_ONLY'})
                try:yield
                finally:journal.close()
            app.router.lifespan_context=local_lifespan
            with TestClient(app) as client:
                response=client.get('/v1/programgarden/execution-status?command_id='+'a'*64,
                    headers={'Authorization':'Bearer '+'t'*40})
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.json()['command']['command_state'],'STAGED_NOT_SENT')
    def test_real_routes_remain_non_transmitting_under_deployment_lock(self):
        from fastapi.testclient import TestClient
        from tests.test_work15_signal_service_regression import service_module,assets
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{
                'WORK15_ENTRY_EXECUTION_OWNER':'WORK15_VM','WORK15_ENTRY_DEPLOY_LOCK':'1',
                'WORK15_VM_ENTRY_DISPATCH_ENABLED':'0'}):
            module=service_module();app=module.create_app(assets(root,'models'),Path(root)/'work15_research.sqlite','t'*40)
            client=TestClient(app);headers={'Authorization':'Bearer '+'t'*40}
            dry=client.post('/v1/programgarden/entry/execute',headers=headers,
                json={'command_id':'a'*64,'generation':1,'dry_run':True})
            self.assertEqual(dry.status_code,200);self.assertFalse(dry.json()['transport_attempted'])
            blocked=client.post('/v1/programgarden/entry/execute',headers=headers,
                json={'command_id':'a'*64,'generation':1,'dry_run':False}).json()
            self.assertIn('ENTRY_DEPLOY_LOCK_ACTIVE',blocked['blockers'])
            self.assertFalse(blocked['execution_permitted'])
            old=client.post('/v1/programgarden/entry/claim',headers=headers,json={}).json()
            self.assertEqual(old['blockers'],['PROGRAMGARDEN_ENTRY_OWNER_DISABLED'])
            self.assertEqual(client.post('/v1/programgarden/order-result',headers=headers,json={}).json()['blockers'],['VM_OWNS_ORDER_RESULTS'])
            self.assertEqual(client.get('/v1/programgarden/execution-status',headers=headers).status_code,200)
            self.assertEqual(client.post('/v1/programgarden/entry/execute',json={}).status_code,401)
            self.assertEqual(client.post('/v1/programgarden/entry/execute',headers=headers,
                json={'command_id':'a'*64,'generation':True,'dry_run':True}).status_code,422)

if __name__=='__main__':unittest.main()
