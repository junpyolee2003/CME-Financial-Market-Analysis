"""Private file publication/rotation and failed-session retry; no broker calls."""
import asyncio,os,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch,AsyncMock
from services.trading.bplus.work15.shared_demo_token import publish,consume,token_path
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime

class TokenRepairTests(unittest.TestCase):
    def test_missing_file_has_specific_role_not_generic_filenotfound(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,'^SHARED_DEMO_TOKEN_FILE_MISSING$'):
                consume(Path(d)/'missing.json')
    def test_producer_and_consumer_share_explicit_absolute_path(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'receiver/token.json'
            with patch.dict(os.environ,{'WORK15_SHARED_DEMO_TOKEN_FILE':str(path)}):
                self.assertEqual(token_path('/producer-root'),SDKBrokerRuntime('/consumer-root').token_path)
            with patch.dict(os.environ,{'WORK15_SHARED_DEMO_TOKEN_FILE':'relative/token.json'}):
                with self.assertRaisesRegex(ValueError,'ABSOLUTE'):token_path('/root')
    def test_atomic_rotation_and_file_permissions_survive_replacement(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'receiver/token.json';expiry=time.time()+3600
            # Deliberate test-only strings; never written to deployment/runtime.
            publish(path,'unit-test-first',expiry)
            self.assertEqual(consume(path),('unit-test-first',expiry))
            publish(path,'unit-test-second',expiry+1)
            self.assertEqual(consume(path),('unit-test-second',expiry+1))
            self.assertEqual(path.stat().st_mode&0o777,0o600)
            path.chmod(0o644)
            with self.assertRaisesRegex(ValueError,'PRIVATE'):consume(path)
    def test_expired_token_and_symlinks_are_not_reused(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'token.json';publish(path,'unit-test-expired',time.time()+100)
            with self.assertRaisesRegex(ValueError,'EXPIRED'):consume(path)
            link=Path(d)/'alias';link.symlink_to(path)
            with self.assertRaises(ValueError):publish(link,'unit-test-new',time.time()+3600)
            with self.assertRaises(OSError):consume(link)
    def test_missing_token_never_constructs_sdk_or_touches_order_journal(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{},clear=True):
            factory=unittest.mock.Mock()
            runtime=SDKBrokerRuntime(d,session_factory=factory)
            with self.assertRaisesRegex(ValueError,'TOKEN_FILE_MISSING'):
                asyncio.run(runtime.connect())
            factory.assert_not_called();self.assertIsNone(runtime.journal)

    def test_partial_connection_failure_is_closed_and_retried(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as d:
                r=SDKBrokerRuntime(d);socket=type('Socket',(),{'close':AsyncMock()})()
                async def broken():
                    self.assertIsNone(r.session)
                    r.session=object();r.real=socket
                    raise ValueError('TEST_SUBSCRIPTION_FAILURE')
                r.connect=AsyncMock(side_effect=broken)
                async def pause(seconds):
                    if r.connect.await_count>=2:raise asyncio.CancelledError
                with patch('services.trading.bplus.work15.sdk_broker_runtime.asyncio.sleep',side_effect=pause):
                    with self.assertRaises(asyncio.CancelledError):await r.run()
                self.assertEqual(r.connect.await_count,2)
                self.assertIsNone(r.session);self.assertIsNone(r.real)
                self.assertEqual(socket.close.await_count,2)
        asyncio.run(scenario())

    def test_rotation_rebinds_tc_on_same_sdk_session_before_broker_poll(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{},clear=True):
                r=SDKBrokerRuntime(d);publish(r.token_path,'unit-test-rotated',time.time()+3600)
                r.shared_token_hash='old';old_socket=type('Socket',(),{'close':AsyncMock()})()
                r.real=old_socket
                session=type('Session',(),{'async_ensure_token':AsyncMock(return_value=True)})()
                r.session=session
                # Stop after successful socket rebinding, before any REST calls.
                class EndProbe(Exception):pass
                r.connect_tc=AsyncMock(side_effect=EndProbe)
                with self.assertRaises(EndProbe):await r.poll()
                session.async_ensure_token.assert_awaited_once_with(force_refresh=True)
                old_socket.close.assert_awaited_once();r.connect_tc.assert_awaited_once()
                self.assertIs(r.session,session);self.assertIsNone(r.protection_task)
                self.assertFalse(r.tc_ack)
        asyncio.run(scenario())
