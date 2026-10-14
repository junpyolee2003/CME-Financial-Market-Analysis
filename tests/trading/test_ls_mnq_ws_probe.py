"""Pure parser + offline async transport tests; no network or real credentials."""
import asyncio
from datetime import datetime, timezone
import json

import httpx
import pytest

from services.trading.ls_mnq_ws_probe import (
    DEMO_WS_URL, parse_ovc, subscription, observe_ovc, read_demo_token,
)
from services.trading.ls_auth_probe import TOKEN_URL


def test_official_demo_endpoint_is_shared_websocket_path():
    assert DEMO_WS_URL == "wss://openapi.ls-sec.co.kr:29443/websocket"


def test_subscribe_is_only_ovc_for_named_contract():
    result = subscription("test-token", "MNQZ26")
    assert result == {
        "header": {"token": "test-token", "tr_type": "3"},
        "body": {"tr_cd": "OVC", "tr_key": "MNQZ26"},
    }
    with pytest.raises(ValueError):
        subscription("test-token", "NQZ26")


def test_parse_ovc_with_correct_korea_timestamp():
    frame = {
        "header": {"tr_cd": "OVC"},
        "body": {"symbol": "MNQZ26", "curpr": "30192.5",
                 "kordate": "20261015", "kortm": "023350"},
    }
    now = datetime(2026, 10, 14, 17, 33, 51, tzinfo=timezone.utc)
    result = parse_ovc(frame, "MNQZ26", now=now)
    assert result["price"] == 30192.5
    assert result["observed_age_seconds"] == 1.0
    assert result["timestamp_parseable"]
    assert result["event_timestamp_utc"] == "2026-10-14T17:33:50+00:00"


def test_bad_symbol_bad_price_and_ack_not_trades():
    sample = {"header": {"tr_cd": "OVC"},
              "body": {"symbol": "NQZ26", "curpr": "30000"}}
    assert parse_ovc(sample, "MNQZ26") is None
    sample["body"]["symbol"] = "MNQZ26"
    sample["body"]["curpr"] = "-10"
    assert parse_ovc(sample, "MNQZ26") is None
    assert parse_ovc({"header": {"tr_cd": "OVC"}, "body": {"rsp_cd": "00000"}}, "MNQZ26") is None
    assert parse_ovc({"header": {"tr_cd": "OVH"}, "body": sample["body"]}, "MNQZ26") is None


def test_oauth_does_not_expose_token_on_failure():
    def handle(request):
        assert request.url == TOKEN_URL
        return httpx.Response(200, json={"access_token": "SENSITIVE_TOKEN"})
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        assert read_demo_token("demo-key", "demo-secret", client) == "SENSITIVE_TOKEN"
    assert read_demo_token("", "") is None


def test_demo_stream_single_connection_no_order(monkeypatch):
    from services.trading import ls_mnq_ws_probe as mod
    calls = []

    class FakeSocket:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *_):
            return False
        async def send(self, message):
            calls.append(json.loads(message))
        async def recv(self):
            data = {
                "header": {"tr_cd": "OVC"},
                "body": {"symbol": "MNQZ26", "curpr": "30190.25",
                         "kordate": "20261015", "kortm": "023350"},
            }
            return json.dumps(data)

    def fake_connect(url, **kwargs):
        assert url == DEMO_WS_URL
        assert ":29443/" in url
        assert ":9443/" not in url
        assert kwargs["max_size"] <= 256 * 1024
        assert kwargs["proxy"] is None  # no system proxy to demo endpoint
        assert kwargs["open_timeout"] >= 15
        return FakeSocket()

    monkeypatch.setattr(mod.websockets, "connect", fake_connect)
    result = asyncio.run(observe_ovc("mock-token", duration_seconds=1))
    assert result["ok"] is True
    assert result["demo_endpoint"] is True
    assert result["order_permission_verified"] is False
    assert result["execution_enabled"] is False
    assert result["quote_stream_observed"] is True
    assert "mock-token" not in str(result)
    assert len(calls) == 1
    assert calls[0]["body"]["tr_cd"] == "OVC"


def test_ws_failure_diagnostics_hide_exception_message_and_secrets():
    from services.trading.ls_mnq_ws_probe import classify_connection_error
    err = ConnectionRefusedError(10061, "Bearer secret-must-not-print")
    result = classify_connection_error(err, "websocket_connect")
    assert result["failure_code"] == "TCP_CONNECTION_REFUSED"
    assert result["failure_stage"] == "websocket_connect"
    assert "secret-must-not-print" not in str(result)
    timeout = classify_connection_error(TimeoutError("token123"), "websocket_connect")
    assert timeout["failure_code"] == "CONNECT_OR_RECEIVE_TIMEOUT"
    assert "token123" not in str(timeout)


def test_ws_failure_keeps_order_and_account_disabled(monkeypatch):
    from services.trading import ls_mnq_ws_probe as mod

    def no_connect(url, **kwargs):
        raise ConnectionRefusedError(10061, "bearer secret")

    monkeypatch.setattr(mod.websockets, "connect", no_connect)
    result = asyncio.run(observe_ovc("fake-token", duration_seconds=1))
    assert result["ok"] is False
    assert result["frames_received"] == 0
    assert result["failure_code"] == "TCP_CONNECTION_REFUSED"
    assert result["failure_stage"] == "websocket_connect"
    assert result["execution_enabled"] is False
    assert result["order_permission_verified"] is False
    assert "secret" not in str(result)


def test_ovc_rejection_code_from_header_is_sanitized(monkeypatch):
    from services.trading import ls_mnq_ws_probe as mod

    class FakeSocket:
        async def __aenter__(self): return self
        async def __aexit__(self, *_): return False
        async def send(self, message): pass
        async def recv(self):
            return json.dumps({"header": {"tr_cd": "OVC", "rsp_cd": "00136"},
                               "body": {"rsp_msg": "do-not-log-sensitive-details"}})

    monkeypatch.setattr(mod.websockets, "connect", lambda *a, **k: FakeSocket())
    result = asyncio.run(observe_ovc("mock-token", duration_seconds=1))
    assert result["subscription_response_codes"] == ["00136"]
    assert result["reason"] == "SERVER_REJECTION_OR_SUBSCRIPTION_ERROR"
    assert not result["quote_stream_observed"]
    assert "do-not-log-sensitive-details" not in str(result)
