"""Offline SDK boundary probe. No broker network, OAuth issuance, WebSocket or orders.

Run as the existing service user from repository root with the Work15 venv.
Only tests the installed SDK token-provider login using an in-memory fake
provider and the exact locally constructed read-only TR request models.
Never touches user credentials, runtime journals or existing service processes.
"""
import asyncio
from datetime import datetime, timezone
from programgarden_finance import LS
from services.trading.bplus.work15.sdk_broker_runtime import blocks

async def main():
    # This synthetic provider is intentionally never connected to real credentials.
    sdk = LS()
    sdk.set_token_provider(provider=lambda **kw: ('TEST_ONLY_NOT_A_REAL_TOKEN', 4102444800.0))
    try:
        # Block common HTTP/network entry points. Provider mode should only
        # consult the synthetic callback and must not issue OAuth.
        import unittest.mock as mock
        import socket
        with mock.patch.object(socket.socket,'connect',side_effect=RuntimeError('NETWORK_PROHIBITED')), \
             mock.patch.object(socket.socket,'connect_ex',side_effect=RuntimeError('NETWORK_PROHIBITED')), \
             mock.patch('asyncio.open_connection',side_effect=RuntimeError('NETWORK_PROHIBITED')):
            result=await sdk.async_login(appkey=None,appsecretkey=None,paper_trading=True)
        print('SDK_PROVIDER_LOGIN', 'PASS' if result is True else 'RETURNED_FALSE')
    except Exception as exc:
        print('SDK_PROVIDER_LOGIN', 'ERROR_CLASS', type(exc).__name__)
    try:
        date=datetime.now(timezone.utc).strftime('%Y%m%d')
        constructed=blocks('MNQZ26',date)
        print('SDK_READONLY_TR_BLOCKS', 'PASS', sorted(constructed))
    except Exception as exc:
        print('SDK_READONLY_TR_BLOCKS', 'ERROR_CLASS', type(exc).__name__)
    print('OFFLINE_ONLY; NO_BROKER_CONNECTION; NO_ORDERS')

if __name__=='__main__':
    asyncio.run(main())
