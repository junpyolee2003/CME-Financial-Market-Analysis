"""Prevent supervisor liveness being mistaken for tested exit capability."""
import inspect
import asyncio,time
from types import SimpleNamespace
from unittest.mock import patch
import unittest
from services.trading.bplus.work15.paper_execution import PaperExecution
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime

class ProtectionAdmissionAttestationTests(unittest.TestCase):
    def test_admission_needs_exit_transport_not_just_supervisor(self):
        src=inspect.getsource(PaperExecution.prepare)
        self.assertIn("self.r.fill_manager.status().get('exit_transport_ready') is True",src)
        self.assertIn("protective_exit_verified=",src)
        self.assertNotIn("protective_exit_verified=self.r.protection_task_running,",src)
    def test_broker_status_exposes_separate_readiness_facts(self):
        s=SDKBrokerRuntime('/tmp/work15-readiness-test').status()
        d=s['operational_readiness']
        self.assertFalse(d['protection_dispatch_attested'])
        self.assertFalse(d['current_tc_ack'])
        self.assertFalse(d['current_broker_snapshot_verified'])
        self.assertFalse(d['execution_permitted'])
    def test_explicit_protection_ownership_remains_required(self):
        src=inspect.getsource(PaperExecution.transmit_reduction)
        self.assertIn('self.consent_for(entry);self.snapshot()',src)
        self.assertIn('EXIT_MUST_ONLY_REDUCE_CONFIRMED_POSITION',src)

if __name__=='__main__':unittest.main()


class AcklessExecutionIntegrationTests(unittest.TestCase):
    def runtime(self):
        r=SDKBrokerRuntime('/tmp/work15-stream-fixture')
        r.real=SimpleNamespace(_ws=object(),_connected_event=asyncio.Event())
        r.real._connected_event.set();r.socket_connected=True
        r.live_market_socket=r.real._ws;r.live_market_at=time.monotonic()
        r.tc_diagnostic.update(sdk_registration_requested=True,listener_channels=['TC1','TC2','TC3'])
        r.rest_tc_crosscheck={'status':'TC_BROKER_FILLS_AGREE_RESEARCH_ONLY','rest_fill_count':2}
        return r
    def test_current_ackless_transport_uses_real_history_and_current_socket_without_faking_ack(self):
        r=self.runtime();self.assertFalse(r.tc_ack)
        self.assertTrue(r.execution_stream_evidence()['ready'])
        self.assertFalse(r.status()['tc_subscription_acknowledged'])
    def test_history_alone_reconnect_staleness_or_integrity_failure_never_authorizes(self):
        for change in ('old','socket','unregistered','empty_history','fault','disconnected'):
            r=self.runtime()
            if change=='old':r.live_market_at-=21
            if change=='socket':r.real._ws=object()
            if change=='unregistered':r.tc_diagnostic['sdk_registration_requested']=False
            if change=='empty_history':r.rest_tc_crosscheck['rest_fill_count']=0
            if change=='fault':r.integrity_fault=True
            if change=='disconnected':r.real._connected_event.clear()
            with self.subTest(change=change):self.assertFalse(r.execution_stream_evidence()['ready'])
    def test_snapshot_accepts_ackless_proof_but_preserves_freshness_and_unknown_order_guard(self):
        r=self.runtime();r.snapshot={'verified':True};r.last_poll=time.monotonic()
        r.journal=SimpleNamespace(state=lambda:{'unknown_count':0})
        p=PaperExecution.__new__(PaperExecution);p.r=r;p.j=r.journal
        self.assertIs(p.snapshot(),r.snapshot)
        r.journal.state=lambda:{'unknown_count':1}
        with self.assertRaisesRegex(ValueError,'UNKNOWN_COMMAND'):p.snapshot()
        r.journal.state=lambda:{'unknown_count':0};r.last_poll-=16
        with self.assertRaisesRegex(ValueError,'FRESH_VERIFIED'):p.snapshot()
    def test_bound_exit_readiness_needs_signed_scope_demo_session_and_live_owner(self):
        r=self.runtime();r.snapshot={'verified':True};r.last_poll=time.monotonic()
        r.journal=SimpleNamespace(state=lambda:{'unknown_count':0})
        order=SimpleNamespace(CIDBT00100=lambda:None,CIDBT01000=lambda:None)
        r.session=SimpleNamespace(token_manager=SimpleNamespace(paper_trading=True),overseas_futureoption=lambda:SimpleNamespace(order=lambda:order))
        r.fill_manager=SimpleNamespace(last={'status':'FLAT_CONFIRMED'})
        r.protection_task_running=True;r.expected='a'*64
        p=PaperExecution.__new__(PaperExecution);p.r=r;p.j=r.journal;p.adapter=SimpleNamespace(session=r.session)
        consent={'contract':'MNQZ26','account_sha256':'a'*64}
        with patch('services.trading.bplus.work15.paper_execution.paper_release.load',return_value=({},consent,'test-only')):
            self.assertTrue(p.exit_transport_readiness()['ready'])
            r.session.token_manager.paper_trading=False
            self.assertFalse(p.exit_transport_readiness()['ready'])
            r.session.token_manager.paper_trading=True;r.protection_task_running=False
            self.assertFalse(p.exit_transport_readiness()['ready'])


class OperatorActivationGuardTests(unittest.TestCase):
    def test_no_release_or_unlock_when_current_stream_or_flatness_not_verified(self):
        from scripts.work15_deploy_operational_wiring import activate_approved_demo
        from pathlib import Path
        import tempfile
        for status in ('REST_ONLY_ACKLESS_OBSERVING','CONNECTED_EVIDENCE_BLOCKED'):
            with tempfile.TemporaryDirectory() as d:
                def request(route):return 200,{'broker_runtime':{'status':status}}
                with self.assertRaisesRegex(RuntimeError,'VERIFIED_FLAT_AND_STREAM'):
                    activate_approved_demo(request,{},Path(d),None)
                self.assertEqual(list(Path(d).iterdir()),[])
    def test_rejected_model_does_not_create_operator_release(self):
        from scripts.work15_deploy_operational_wiring import activate_approved_demo
        from pathlib import Path
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            def request(route):
                if route.endswith('/status'):
                    return 200,{'control':{'workflow_active':False},'broker_runtime':{'status':'BROKER_EVIDENCE_VERIFIED',
                        'protection':{'status':'FLAT_CONFIRMED'},'unknown_commands':0,
                        'execution_stream_evidence':{'ready':True}}}
                return 200,{'model_release_status':'REJECTED_HOLD','model_release_id':'legacy','model_release_hash':'a'*64}
            with self.assertRaisesRegex(RuntimeError,'ACTIVE_FROZEN_MODEL'):
                activate_approved_demo(request,{},Path(d),None)
            self.assertEqual(list(Path(d).iterdir()),[])
